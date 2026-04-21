# Test Scenarios for Video Deduplication

This document describes the test scenarios used to validate the video deduplication skill.

## Test Set Requirements

A valid test set should include:

1. **Two identical files** - Should be detected by Stage 1
2. **Same video at different resolutions** (1080p vs 720p) - Should be detected by Stage 2 with similarity >80%
3. **Completely different videos** - Should have no matches

## Detailed Test Cases

### Test Case 1: Exact Duplicates (Stage 1)

**Description**: Two files that are byte-for-byte identical
**Expected Result**: 
- Stage 1: Detected as duplicate group
- Stage 2: Also detected (but Stage 1 should catch it first)
**Validation**: Files have identical size and MD5 hash

### Test Case 2: Different Resolutions (Stage 2)

**Description**: Same video content encoded at different resolutions
**Examples**:
- 1080p (1920×1080) vs 720p (1280×720)
- 4K (3840×2160) vs 1080p
**Expected Result**:
- Stage 1: Not detected (different file sizes)
- Stage 2: Detected with similarity >80%
**Validation**: Visual content matches despite resolution difference

### Test Case 3: Different Encodings (Stage 2)

**Description**: Same video with different codecs or containers
**Examples**:
- H.264 vs H.265 (HEVC)
- MP4 vs MKV container
- Different bitrates (8 Mbps vs 4 Mbps)
**Expected Result**:
- Stage 1: Not detected (different file sizes/encodings)
- Stage 2: Detected with similarity >80%
**Validation**: Same visual content despite encoding differences

### Test Case 4: Edited Versions (Stage 2)

**Description**: Same video with different edits
**Examples**:
- Trimmed beginning/end (different duration)
- Different cuts or scene selections
- Watermarked vs clean version
**Expected Result**:
- Stage 1: Not detected
- Stage 2: Partial detection based on overlapping content
- Similarity score depends on overlap percentage
**Validation**: Overlapping sections should match

### Test Case 5: Completely Different Videos

**Description**: Videos with no relation
**Expected Result**:
- Stage 1: No detection
- Stage 2: Similarity <80% (ideally much lower)
**Validation**: No false positives

## Performance Requirements

### Timing Benchmarks
- **Stage 1**: Should complete in seconds for 100 files
- **Stage 2**: 17×1GB videos should complete in minutes to tens of minutes
- **Memory**: Should not exceed available RAM for typical collections

### Accuracy Requirements
- **False positive rate**: <5% for Stage 2
- **False negative rate**: <10% for Stage 2 (missed duplicates)
- **Stage 1 must be 100% accurate** for exact duplicates

## Edge Cases

### Short Videos
- Videos shorter than MIN_VIDEO_DURATION_SECONDS (2 seconds) should be skipped
- Very short videos may not have enough frames for reliable comparison

### Corrupted Files
- Corrupted videos should be skipped gracefully
- Processing should continue for other files
- Errors should be logged but not crash the process

### Large Collections
- Folders with >100 videos should complete within reasonable time
- Memory usage should scale linearly or better
- Consider sampling strategies for very large collections

### Mixed Content
- Folders containing both videos and other files should only process videos
- Non-video files should be ignored

## Validation Process

To validate the skill:

1. **Create test dataset** with the required scenarios
2. **Run Stage 1 only**: Verify exact duplicates are found
3. **Run full analysis**: Verify all scenarios are detected appropriately
4. **Check output formats**: JSON and Markdown should be readable and accurate
5. **Verify error handling**: Test with corrupted files, missing dependencies, etc.

## Sample Test Commands

```bash
# Test with sample dataset
python scripts/video_dedup.py /path/to/test_dataset --stage 1
python scripts/video_dedup.py /path/to/test_dataset --stage 2 --verbose

# Test error handling
python scripts/video_dedup.py /path/to/nonexistent
python scripts/video_dedup.py /path/to/empty_folder
```

## Success Criteria

The skill is considered validated when:

1. All test cases pass with expected results
2. Performance meets requirements for typical use cases
3. Output formats are correct and useful
4. Error handling is robust
5. Documentation is clear and complete