---
name: video-dedup
description: Detect duplicate and similar video files using two-stage analysis. Stage 1: fast byte-level duplicate detection (MD5 + file size). Stage 2: perceptual hash comparison for different versions of the same video (different resolutions, encodings, edits). Use when you need to find duplicate videos, identify similar content across different file formats, or clean up redundant video collections.
---

# Video Deduplication Skill

## Overview

This skill provides a two-stage approach to detect duplicate and similar video files. It first performs fast byte-level duplicate detection, then uses perceptual hashing to identify different versions of the same video content (different resolutions, encodings, or edits).

## Quick Start

### Basic Usage

```bash
# Run the deduplication script
python scripts/video_dedup.py /path/to/video/folder
```

### Output Format

The script generates:
1. `duplicates.json` - Complete duplicate groups (Stage 1)
2. `similar_videos.json` - Similar video pairs with similarity scores (Stage 2)
3. `summary.md` - Human-readable summary

## Two-Stage Detection Strategy

### Stage 1: Fast Duplicate Detection (Byte-Level)

**Purpose**: Find exact duplicate files quickly
**Method**: 
- Calculate file size + MD5 hash
- Group files with identical size and hash
**Output**: Groups of identical files

### Stage 2: Perceptual Hash Comparison

**Purpose**: Find different versions of the same video
**Method**:
- Extract frames at fixed intervals (avoid scene detection)
- Calculate perceptual hashes (pHash) for key frames
- Compare hashes across files
- Threshold: ≥80% similarity = "same video, different version"
**Output**: Similar video pairs with similarity scores

## Supported Scenarios

### Must Detect
- Same source video, different resolution (1080p vs 720p)
- Same video with different encoding (H.264 vs H.265, MP4 vs MKV)
- Edited versions (trimmed beginning/end, different cuts)
- Different file sizes but same visual content

### Technical Constraints
- **Dependency check**: Automatically detects missing tools (ffmpeg, python libraries)
- **Frame extraction**: Fixed time intervals (no scene detection to avoid hangs)
- **Performance**: 17×1GB videos should complete in minutes to tens of minutes
- **Error handling**: Skips corrupted files, continues processing

## Script Details

### Main Script: `scripts/video_dedup.py`

See [scripts/video_dedup.py](scripts/video_dedup.py) for implementation details.

### Configuration Options

Key parameters in the script:
- `SIMILARITY_THRESHOLD`: 0.8 (80%)
- `FRAME_INTERVAL_SECONDS`: 5 (extract frame every 5 seconds)
- `MAX_FRAMES_PER_VIDEO`: 20 (limit for very long videos)
- `MIN_VIDEO_DURATION_SECONDS`: 2 (skip very short videos)

## Usage Examples

### Example 1: Basic Deduplication

```bash
python scripts/video_dedup.py /path/to/your/video/folder
```

### Example 2: Custom Output Directory

```bash
python scripts/video_dedup.py /path/to/videos --output ./results
```

### Example 3: Only Stage 1 (Fast Check)

```bash
python scripts/video_dedup.py /path/to/videos --stage 1
```

## Output Interpretation

### JSON Output Structure

**duplicates.json**:
```json
{
  "groups": [
    {
      "files": ["video1.mp4", "video2.mp4"],
      "size_bytes": 1048576000,
      "md5": "abc123..."
    }
  ]
}
```

**similar_videos.json**:
```json
{
  "pairs": [
    {
      "file_a": "video_1080p.mp4",
      "file_b": "video_720p.mp4", 
      "similarity": 0.92,
      "notes": "Same content, different resolution"
    }
  ]
}
```

## Testing & Validation

The skill includes test scenarios in `references/test_scenarios.md`:

1. Two identical files (Stage 1 detection)
2. Same video at 1080p and 720p (Stage 2 detection, similarity >80%)
3. Completely different videos (no matches)

## Performance Considerations

- **Large folders** (>100 videos): Consider sampling or batch processing
- **Memory usage**: Frame hashes are stored in memory; large collections may need optimization
- **Parallel processing**: The script supports parallel frame extraction for faster processing

## Troubleshooting

### Common Issues

1. **Missing ffmpeg**: Install with `brew install ffmpeg` (macOS) or `apt install ffmpeg` (Linux)
2. **Python library missing**: Run `pip install imagehash opencv-python`
3. **Permission errors**: Ensure read access to video files
4. **Corrupted videos**: Script skips unreadable files and logs errors

### Debug Mode

```bash
python scripts/video_dedup.py /path/to/videos --verbose --debug
```

## References

- [Test Scenarios](references/test_scenarios.md) - Validation test cases
- [Technical Details](references/technical_details.md) - Algorithm explanations
- [Performance Benchmarks](references/benchmarks.md) - Timing and resource usage