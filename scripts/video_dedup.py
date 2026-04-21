#!/usr/bin/env python3
"""
Video Deduplication Tool
Two-stage duplicate detection for video files

Stage 1: Fast byte-level duplicate detection (file size + MD5)
Stage 2: Perceptual hash comparison for different versions of same video
"""

import os
import sys
import json
import hashlib
import subprocess
import argparse
from pathlib import Path
from typing import List, Dict, Tuple, Set, Optional
from dataclasses import dataclass, asdict
from datetime import datetime
import concurrent.futures
from collections import defaultdict

# Optional imports for Stage 2
try:
    import cv2
    import imagehash
    from PIL import Image
    import numpy as np
    STAGE2_AVAILABLE = True
except ImportError:
    STAGE2_AVAILABLE = False
    print("Warning: Stage 2 dependencies not available. Install with: pip install opencv-python imagehash Pillow numpy")

# Configuration
SIMILARITY_THRESHOLD = 0.8  # 80% similarity
FRAME_INTERVAL_SECONDS = 5  # Extract frame every 5 seconds
MAX_FRAMES_PER_VIDEO = 20   # Limit frames for very long videos
MIN_VIDEO_DURATION_SECONDS = 2  # Skip very short videos
SUPPORTED_EXTENSIONS = {'.mp4', '.avi', '.mkv', '.mov', '.wmv', '.flv', '.webm', '.m4v'}

@dataclass
class VideoFile:
    """Metadata for a video file"""
    path: Path
    size: int
    md5: Optional[str] = None
    duration: Optional[float] = None
    resolution: Optional[Tuple[int, int]] = None
    frame_hashes: Optional[List[str]] = None

@dataclass
class DuplicateGroup:
    """Group of identical files (Stage 1)"""
    files: List[Path]
    size: int
    md5: str

@dataclass
class SimilarPair:
    """Pair of similar videos (Stage 2)"""
    file_a: Path
    file_b: Path
    similarity: float
    notes: str = ""

class VideoDedup:
    def __init__(self, video_dir: Path, output_dir: Optional[Path] = None, 
                 stage: int = 2, verbose: bool = False, debug: bool = False):
        self.video_dir = Path(video_dir)
        self.output_dir = output_dir or self.video_dir / "dedup_results"
        self.stage = stage
        self.verbose = verbose
        self.debug = debug
        
        # Results storage
        self.video_files: List[VideoFile] = []
        self.duplicate_groups: List[DuplicateGroup] = []
        self.similar_pairs: List[SimilarPair] = []
        
        # Create output directory
        self.output_dir.mkdir(exist_ok=True)
        
        # Check dependencies
        self._check_dependencies()
    
    def _check_dependencies(self):
        """Check for required tools and libraries"""
        # Check ffmpeg
        try:
            subprocess.run(['ffmpeg', '-version'], capture_output=True, check=True)
            self.ffmpeg_available = True
        except (subprocess.CalledProcessError, FileNotFoundError):
            self.ffmpeg_available = False
            print("Warning: ffmpeg not found. Install with:")
            print("  macOS: brew install ffmpeg")
            print("  Ubuntu/Debian: sudo apt install ffmpeg")
            print("  Windows: Download from ffmpeg.org")
        
        # Check Stage 2 dependencies
        if self.stage >= 2 and not STAGE2_AVAILABLE:
            print("Warning: Stage 2 dependencies not available. Falling back to Stage 1 only.")
            self.stage = 1
    
    def _get_video_files(self) -> List[Path]:
        """Find all video files in directory"""
        video_files = []
        for ext in SUPPORTED_EXTENSIONS:
            video_files.extend(self.video_dir.rglob(f"*{ext}"))
            video_files.extend(self.video_dir.rglob(f"*{ext.upper()}"))
        
        # Remove duplicates and sort
        video_files = list(set(video_files))
        video_files.sort()
        
        if self.verbose:
            print(f"Found {len(video_files)} video files")
        
        return video_files
    
    def _calculate_md5(self, filepath: Path, chunk_size: int = 8192) -> str:
        """Calculate MD5 hash of file"""
        md5_hash = hashlib.md5()
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(chunk_size), b''):
                md5_hash.update(chunk)
        return md5_hash.hexdigest()
    
    def _get_video_duration(self, filepath: Path) -> Optional[float]:
        """Get video duration using ffprobe"""
        if not self.ffmpeg_available:
            return None
        
        try:
            cmd = [
                'ffprobe', '-v', 'error', '-show_entries', 
                'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1',
                str(filepath)
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            duration = float(result.stdout.strip())
            return duration
        except (subprocess.CalledProcessError, ValueError):
            if self.debug:
                print(f"  Could not get duration for {filepath.name}")
            return None
    
    def _extract_frames(self, video_file: VideoFile) -> List[str]:
        """Extract frames at fixed intervals and calculate perceptual hashes"""
        if not self.ffmpeg_available or video_file.duration is None:
            return []
        
        # Calculate number of frames to extract
        total_frames = min(int(video_file.duration / FRAME_INTERVAL_SECONDS), MAX_FRAMES_PER_VIDEO)
        if total_frames < 1:
            return []
        
        frame_hashes = []
        
        # Extract frames at intervals
        for i in range(total_frames):
            timestamp = i * FRAME_INTERVAL_SECONDS
            
            # Extract frame using ffmpeg
            temp_image = self.output_dir / f"temp_frame_{video_file.path.stem}_{i}.jpg"
            try:
                cmd = [
                    'ffmpeg', '-ss', str(timestamp), '-i', str(video_file.path),
                    '-vframes', '1', '-q:v', '2', '-y', str(temp_image)
                ]
                subprocess.run(cmd, capture_output=True, check=True)
                
                # Calculate perceptual hash
                if temp_image.exists():
                    img = Image.open(temp_image)
                    hash_value = str(imagehash.phash(img))
                    frame_hashes.append(hash_value)
                    
                    # Clean up temp file
                    temp_image.unlink()
                    
            except (subprocess.CalledProcessError, Exception) as e:
                if self.debug:
                    print(f"  Error extracting frame at {timestamp}s: {e}")
                continue
        
        return frame_hashes
    
    def _calculate_similarity(self, hashes_a: List[str], hashes_b: List[str]) -> float:
        """Calculate similarity between two sets of frame hashes"""
        if not hashes_a or not hashes_b:
            return 0.0
        
        # Use Hamming distance for perceptual hashes
        total_distance = 0
        comparisons = 0
        
        # Compare each hash in A to each hash in B
        for hash_a in hashes_a:
            for hash_b in hashes_b:
                # Calculate Hamming distance (number of different bits)
                distance = sum(c1 != c2 for c1, c2 in zip(hash_a, hash_b))
                max_distance = len(hash_a) * 4  # Each hex char = 4 bits
                similarity = 1.0 - (distance / max_distance)
                total_distance += distance
                comparisons += 1
        
        if comparisons == 0:
            return 0.0
        
        avg_similarity = 1.0 - (total_distance / (comparisons * len(hashes_a[0]) * 4))
        return avg_similarity
    
    def stage1_fast_deduplication(self):
        """Stage 1: Fast byte-level duplicate detection"""
        print("=== Stage 1: Fast Duplicate Detection ===")
        
        # Group files by size first (fast filter)
        size_groups = defaultdict(list)
        for video in self.video_files:
            size_groups[video.size].append(video)
        
        # Check groups with same size
        for size, videos in size_groups.items():
            if len(videos) <= 1:
                continue
            
            # Calculate MD5 for files with same size
            md5_groups = defaultdict(list)
            for video in videos:
                if video.md5 is None:
                    video.md5 = self._calculate_md5(video.path)
                md5_groups[video.md5].append(video)
            
            # Create duplicate groups
            for md5, md5_videos in md5_groups.items():
                if len(md5_videos) > 1:
                    group = DuplicateGroup(
                        files=[v.path for v in md5_videos],
                        size=size,
                        md5=md5
                    )
                    self.duplicate_groups.append(group)
        
        print(f"Found {len(self.duplicate_groups)} duplicate groups")
    
    def stage2_perceptual_comparison(self):
        """Stage 2: Perceptual hash comparison for similar videos"""
        print("\n=== Stage 2: Perceptual Hash Comparison ===")
        
        # Skip if Stage 1 found duplicates (those are already exact matches)
        files_to_compare = [v for v in self.video_files 
                           if not any(v.path in group.files for group in self.duplicate_groups)]
        
        print(f"Comparing {len(files_to_compare)} unique files...")
        
        # Extract frame hashes in parallel
        print("Extracting frame hashes...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            future_to_video = {executor.submit(self._extract_frames, video): video 
                              for video in files_to_compare}
            
            for future in concurrent.futures.as_completed(future_to_video):
                video = future_to_video[future]
                try:
                    video.frame_hashes = future.result()
                    if self.verbose and video.frame_hashes:
                        print(f"  {video.path.name}: extracted {len(video.frame_hashes)} frames")
                except Exception as e:
                    if self.debug:
                        print(f"  Error processing {video.path.name}: {e}")
                    video.frame_hashes = []
        
        # Compare all pairs
        print("Comparing video pairs...")
        total_comparisons = len(files_to_compare) * (len(files_to_compare) - 1) // 2
        comparison_count = 0
        
        for i in range(len(files_to_compare)):
            video_a = files_to_compare[i]
            
            for j in range(i + 1, len(files_to_compare)):
                video_b = files_to_compare[j]
                
                # Skip if either has no frame hashes
                if not video_a.frame_hashes or not video_b.frame_hashes:
                    continue
                
                similarity = self._calculate_similarity(video_a.frame_hashes, video_b.frame_hashes)
                
                if similarity >= SIMILARITY_THRESHOLD:
                    # Determine likely reason for similarity
                    notes = []
                    if video_a.size != video_b.size:
                        notes.append(f"different sizes: {video_a.size:,} vs {video_b.size:,} bytes")
                    if video_a.duration and video_b.duration:
                        duration_diff = abs(video_a.duration - video_b.duration)
                        if duration_diff > 10:  # More than 10 seconds difference
                            notes.append(f"duration diff: {duration_diff:.1f}s")
                    
                    note_str = "Same content" + (f" ({', '.join(notes)})" if notes else "")
                    
                    pair = SimilarPair(
                        file_a=video_a.path,
                        file_b=video_b.path,
                        similarity=similarity,
                        notes=note_str
                    )
                    self.similar_pairs.append(pair)
                
                comparison_count += 1
                if comparison_count % 100 == 0 and self.verbose:
                    print(f"  Completed {comparison_count}/{total_comparisons} comparisons")
        
        print(f"Found {len(self.similar_pairs)} similar video pairs (≥{SIMILARITY_THRESHOLD*100:.0f}% similarity)")
    
    def run(self):
        """Run the complete deduplication process"""
        print(f"Video Deduplication Tool")
        print(f"Directory: {self.video_dir}")
        print(f"Output: {self.output_dir}")
        print(f"Stage: {self.stage}")
        print("-" * 50)
        
        # Step 1: Find all video files
        file_paths = self._get_video_files()
        if not file_paths:
            print("No video files found!")
            return
        
        # Step 2: Collect metadata
        print("Collecting file metadata...")
        for filepath in file_paths:
            try:
                size = filepath.stat().st_size
                duration = self._get_video_duration(filepath)
                
                video = VideoFile(
                    path=filepath,
                    size=size,
                    duration=duration
                )
                self.video_files.append(video)
                
                if self.verbose:
                    print(f"  {filepath.name}: {size:,} bytes, {duration or 'unknown'}s")
                    
            except Exception as e:
                if self.debug:
                    print(f"  Error processing {filepath.name}: {e}")
        
        print(f"Processed {len(self.video_files)} video files")
        
        # Step 3: Run Stage 1
        self.stage1_fast_deduplication()
        
        # Step 4: Run Stage 2 if requested
        if self.stage >= 2 and len(self.video_files) > 1:
            self.stage2_perceptual_comparison()
        
        # Step 5: Save results
        self._save_results()
        
        # Step 6: Print summary
        self._print_summary()
    
    def _save_results(self):
        """Save results to JSON files"""
        # Save duplicate groups
        duplicates_data = {
            "generated_at": datetime.now().isoformat(),
            "video_dir": str(self.video_dir),
            "stage": self.stage,
            "groups": [asdict(group) for group in self.duplicate_groups]
        }
        
        with open(self.output_dir / "duplicates.json", 'w', encoding='utf-8') as f:
            json.dump(duplicates_data, f, indent=2, default=str)
        
        # Save similar pairs
        similar_data = {
            "generated_at": datetime.now().isoformat(),
            "video_dir": str(self.video_dir),
            "similarity_threshold": SIMILARITY_THRESHOLD,
            "pairs": [asdict(pair) for pair in self.similar_pairs]
        }
        
        with open(self.output_dir / "similar_videos.json", 'w', encoding='utf-8') as f:
            json.dump(similar_data, f, indent=2, default=str)
        
        # Generate markdown summary
        self._generate_markdown_summary()
    
    def _generate_markdown_summary(self):
        """Generate human-readable markdown summary"""
        summary_path = self.output_dir / "summary.md"
        
        with open(summary_path, 'w', encoding='utf-8') as f:
            f.write(f"# Video Deduplication Results\n\n")
            f.write(f"**Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"**Directory**: `{self.video_dir}`\n")
            f.write(f"**Total files**: {len(self.video_files)}\n")
            f.write(f"**Stage**: {self.stage}\n\n")
            
            # Duplicate groups
            f.write("## Exact Duplicates (Stage 1)\n\n")
            if self.duplicate_groups:
                f.write(f"Found **{len(self.duplicate_groups)}** duplicate groups:\n\n")
                for i, group in enumerate(self.duplicate_groups, 1):
                    f.write(f"### Group {i}\n")
                    f.write(f"- **Size**: {group.size:,} bytes\n")
                    f.write(f"- **MD5**: `{group.md5}`\n")
                    f.write(f"- **Files**:\n")
                    for filepath in group.files:
                        f.write(f"  - `{filepath.relative_to(self.video_dir)}`\n")
                    f.write("\n")
            else:
                f.write("No exact duplicates found.\n\n")
            
            # Similar pairs
            if self.stage >= 2:
                f.write("## Similar Videos (Stage 2)\n\n")
                if self.similar_pairs:
                    f.write(f"Found **{len(self.similar_pairs)}** similar pairs (≥{SIMILARITY_THRESHOLD*100:.0f}% similarity):\n\n")
                    f.write("| Similarity | File A | File B | Notes |\n")
                    f.write("|------------|--------|--------|-------|\n")
                    for pair in self.similar_pairs:
                        rel_a = pair.file_a.relative_to(self.video_dir)
                        rel_b = pair.file_b.relative_to(self.video_dir)
                        f.write(f"| {pair.similarity:.2f} | `{rel_a}` | `{rel_b}` | {pair.notes} |\n")
                    f.write("\n")
                else:
                    f.write("No similar videos found.\n\n")
            
            # Recommendations
            f.write("## Recommendations\n\n")
            total_duplicate_files = sum(len(group.files) for group in self.duplicate_groups)
            total_similar_files = len(set().union(*[(pair.file_a, pair.file_b) for pair in self.similar_pairs]))
            
            if total_duplicate_files > 0:
                f.write(f"1. **Exact duplicates**: {total_duplicate_files} files can be safely deleted, keeping one copy from each group.\n")
            
            if total_similar_files > 0:
                f.write(f"2. **Similar videos**: {total_similar_files} files appear to be different versions of the same content. Review manually to decide which version to keep.\n")
            
            if total_duplicate_files == 0 and total_similar_files == 0:
                f.write("No duplicates or similar videos found. Your collection appears clean!\n")
            
            f.write("\n## Next Steps\n\n")
            f.write("1. Review the duplicate groups above\n")
            f.write("2. For each group, decide which file to keep (usually the highest quality or most complete version)\n")
            f.write("3. Move or delete the redundant files\n")
            f.write("4. For similar videos, compare manually to decide which version is best\n\n")
            f.write("**Note**: Always verify important files before deletion!\n")
    
    def _print_summary(self):
        """Print summary to console"""
        print("\n" + "="*50)
        print("SUMMARY")
        print("="*50)
        
        total_files = len(self.video_files)
        total_duplicate_groups = len(self.duplicate_groups)
        total_duplicate_files = sum(len(group.files) for group in self.duplicate_groups)
        total_similar_pairs = len(self.similar_pairs)
        
        print(f"Total video files: {total_files}")
        print(f"Exact duplicate groups: {total_duplicate_groups}")
        print(f"Files in duplicate groups: {total_duplicate_files}")
        
        if self.stage >= 2:
            print(f"Similar video pairs: {total_similar_pairs}")
        
        print(f"\nResults saved to: {self.output_dir}")
        print(f"  - duplicates.json (Stage 1 results)")
        print(f"  - similar_videos.json (Stage 2 results)")
        print(f"  - summary.md (Human-readable summary)")
        
        if total_duplicate_groups > 0:
            print("\nDuplicate groups found:")
            for i, group in enumerate(self.duplicate_groups, 1):
                print(f"  Group {i}: {len(group.files)} files, {group.size:,} bytes each")
                for filepath in group.files[:3]:  # Show first 3 files
                    print(f"    - {filepath.relative_to(self.video_dir)}")
                if len(group.files) > 3:
                    print(f"    - ... and {len(group.files)-3} more")


def main():
    parser = argparse.ArgumentParser(description='Video deduplication tool')
    parser.add_argument('directory', help='Directory containing video files')
    parser.add_argument('--output', '-o', help='Output directory (default: <video_dir>/dedup_results)')
    parser.add_argument('--stage', type=int, choices=[1, 2], default=2,
                       help='Detection stage (1=fast only, 2=full analysis)')
    parser.add_argument('--verbose', '-v', action='store_true', help='Verbose output')
    parser.add_argument('--debug', action='store_true', help='Debug mode')
    
    args = parser.parse_args()
    
    video_dir = Path(args.directory)
    if not video_dir.exists() or not video_dir.is_dir():
        print(f"Error: Directory not found: {video_dir}")
        sys.exit(1)
    
    dedup = VideoDedup(
        video_dir=video_dir,
        output_dir=Path(args.output) if args.output else None,
        stage=args.stage,
        verbose=args.verbose,
        debug=args.debug
    )
    
    try:
        dedup.run()
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\nError: {e}")
        if args.debug:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()