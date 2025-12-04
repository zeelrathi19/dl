#!/usr/bin/env python3
"""
Main script for Driving License OCR Text Extractor

Usage:
    python main.py <image_path> [--no-viz]
    python main.py --batch <directory> [--no-viz]
"""

import argparse
import sys
from pathlib import Path
from src.core.extractor import DrivingLicenseExtractor


def process_single_image(image_path: str, enable_visualization: bool = True):
    """
    Process a single image.
    
    Args:
        image_path: Path to the image file
        enable_visualization: Whether to generate annotated images
    """
    if not Path(image_path).exists():
        print(f"Error: Image file not found: {image_path}")
        sys.exit(1)
    
    print(f"Processing: {image_path}")
    print("-" * 60)
    
    try:
        extractor = DrivingLicenseExtractor(
            enable_visualization=enable_visualization,
            output_dir="output",
            annotated_dir="output/annotated"
        )
        
        result = extractor.extract(image_path)
        
        print(f"âœ“ Successfully extracted {result['total_text_regions']} text regions")
        print(f"âœ“ Best preprocessing method: {result.get('preprocessing_method', 'default')}")
        print(f"âœ“ Best PSM mode: {result.get('psm_mode', 6)}")
        print(f"âœ“ JSON output saved to: {result['json_output_path']}")
        
        if enable_visualization:
            print(f"âœ“ Annotated image saved to: {result['annotated_image_path']}")
        
        if extractor.save_preprocessing_steps:
            print(f"âœ“ Preprocessing steps saved to: {extractor.debug_dir}/")
            if 'best_preprocessed_image' in result:
                print(f"âœ“ Best preprocessed image: {result['best_preprocessed_image']}")
        
        print("\nSample extracted texts:")
        for i, item in enumerate(result['extracted_texts'][:5], 1):
            print(f"  {i}. {item['text']} (confidence: {item['confidence']}%)")
        
        if len(result['extracted_texts']) > 5:
            print(f"  ... and {len(result['extracted_texts']) - 5} more")
        
        return result
        
    except Exception as e:
        print(f"Error processing image: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def process_batch(directory: str, enable_visualization: bool = True):
    """
    Process all images in a directory.
    
    Args:
        directory: Path to directory containing images
        enable_visualization: Whether to generate annotated images
    """
    dir_path = Path(directory)
    if not dir_path.exists() or not dir_path.is_dir():
        print(f"Error: Directory not found: {directory}")
        sys.exit(1)
    
    # Supported image extensions
    image_extensions = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}
    
    # Find all image files
    image_files = [
        f for f in dir_path.iterdir()
        if f.is_file() and f.suffix.lower() in image_extensions
    ]
    
    if not image_files:
        print(f"Error: No image files found in {directory}")
        sys.exit(1)
    
    print(f"Found {len(image_files)} image(s) to process")
    print("=" * 60)
    
    extractor = DrivingLicenseExtractor(
        enable_visualization=enable_visualization,
        output_dir="output",
        annotated_dir="output/annotated"
    )
    
    results = []
    for i, image_path in enumerate(image_files, 1):
        print(f"\n[{i}/{len(image_files)}] Processing: {image_path.name}")
        print("-" * 60)
        
        try:
            result = extractor.extract(str(image_path))
            results.append(result)
            print(f"âœ“ Extracted {result['total_text_regions']} text regions")
            print(f"  Best method: {result.get('preprocessing_method', 'default')} (PSM {result.get('psm_mode', 6)})")
            
        except Exception as e:
            print(f"âœ— Error processing {image_path.name}: {e}")
            continue
    
    # Summary
    print("\n" + "=" * 60)
    print("BATCH PROCESSING SUMMARY")
    print("=" * 60)
    print(f"Total images processed: {len(results)}/{len(image_files)}")
    print(f"Total text regions extracted: {sum(r['total_text_regions'] for r in results)}")
    print(f"Output directory: output/")
    if enable_visualization:
        print(f"Annotated images directory: output/annotated/")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Extract text from driving license images using OCR",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process a single image
  python main.py data/dl1.jpg
  
  # Process a single image without visualization
  python main.py data/dl1.jpg --no-viz
  
  # Process all images in a directory
  python main.py --batch data/
  
  # Process all images without visualization
  python main.py --batch data/ --no-viz
        """
    )
    
    parser.add_argument(
        'image_path',
        nargs='?',
        help='Path to a single image file to process'
    )
    
    parser.add_argument(
        '--batch',
        dest='batch_dir',
        help='Process all images in the specified directory'
    )
    
    parser.add_argument(
        '--no-viz',
        action='store_true',
        help='Disable visualization (do not generate annotated images)'
    )
    
    args = parser.parse_args()
    
    # Determine mode
    if args.batch_dir:
        # Batch mode
        process_batch(args.batch_dir, enable_visualization=not args.no_viz)
    elif args.image_path:
        # Single image mode
        process_single_image(args.image_path, enable_visualization=not args.no_viz)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
