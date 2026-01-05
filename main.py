#!/usr/bin/env python3
"""
OptiBot Daily Job - Main Entry Point

This script wraps the scraper and uploader to run as a daily job.
It will:
1. Re-scrape all articles from support.optisigns.com
2. Detect new/updated articles (using content hash)
3. Upload only the changed files (delta) to OpenAI Vector Store

Usage:
    python main.py [--full-scrape] [--force-upload]

Environment Variables:
    OPENAI_API_KEY: Required for uploading to OpenAI
"""

import os
import sys
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).parent / "scripts"))

from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

log_filename = LOG_DIR / f"job_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.log"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_filename),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def run_scraper(full_scrape: bool = False) -> dict:
    """Run the article scraper."""
    from scraper import OptiSignsScraper
    
    logger.info("=" * 60)
    logger.info("STEP 1: SCRAPING ARTICLES")
    logger.info("=" * 60)
    
    scraper = OptiSignsScraper()
    
    # If full_scrape, clear metadata to force re-download
    if full_scrape:
        logger.info("Full scrape requested - clearing metadata")
        scraper.metadata = {}
    
    scraper.scrape_all()
    
    return scraper.stats


def run_uploader(force_upload: bool = False) -> dict:
    """Run the vector store uploader."""
    from upload_to_vectorstore import VectorStoreUploader
    
    logger.info("=" * 60)
    logger.info("STEP 2: UPLOADING TO VECTOR STORE")
    logger.info("=" * 60)
    
    # Check for API key
    if not os.getenv('OPENAI_API_KEY'):
        logger.error("OPENAI_API_KEY not set - skipping upload")
        return {'error': 'OPENAI_API_KEY not set'}
    
    uploader = VectorStoreUploader()
    uploader.upload_all(force=force_upload, create_assistant=True)
    
    return {
        'stats': uploader.stats,
        'vector_store_id': uploader.upload_metadata.get('vector_store_id'),
        'assistant_id': uploader.upload_metadata.get('assistant_id')
    }


def save_job_summary(scrape_stats: dict, upload_result: dict):
    """Save a summary of the job run."""
    summary = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'scrape': {
            'added': scrape_stats.get('added', 0),
            'updated': scrape_stats.get('updated', 0),
            'skipped': scrape_stats.get('skipped', 0),
            'errors': scrape_stats.get('errors', 0)
        },
        'upload': upload_result
    }
    
    # Save to latest summary file
    summary_file = LOG_DIR / "latest_job_summary.json"
    with open(summary_file, 'w') as f:
        json.dump(summary, f, indent=2)
    
    # Also append to history
    history_file = LOG_DIR / "job_history.jsonl"
    with open(history_file, 'a') as f:
        f.write(json.dumps(summary) + '\n')
    
    logger.info("=" * 60)
    logger.info("JOB SUMMARY")
    logger.info("=" * 60)
    logger.info(f"Scrape - Added: {summary['scrape']['added']}, "
                f"Updated: {summary['scrape']['updated']}, "
                f"Skipped: {summary['scrape']['skipped']}, "
                f"Errors: {summary['scrape']['errors']}")
    
    if 'error' in upload_result:
        logger.error(f"Upload - Error: {upload_result['error']}")
    else:
        upload_stats = upload_result.get('stats', {})
        logger.info(f"Upload - Uploaded: {upload_stats.get('uploaded', 0)}, "
                    f"Skipped: {upload_stats.get('skipped', 0)}, "
                    f"Errors: {upload_stats.get('errors', 0)}")
        logger.info(f"Vector Store ID: {upload_result.get('vector_store_id')}")
        logger.info(f"Assistant ID: {upload_result.get('assistant_id')}")
    
    logger.info("=" * 60)
    
    return summary


def main():
    """Main entry point for the daily job."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description='OptiBot Daily Job - Scrape and Upload Support Articles'
    )
    parser.add_argument(
        '--full-scrape', 
        action='store_true',
        help='Force full re-scrape of all articles (ignore cache)'
    )
    parser.add_argument(
        '--force-upload',
        action='store_true', 
        help='Force re-upload all files to vector store'
    )
    parser.add_argument(
        '--scrape-only',
        action='store_true',
        help='Only run scraper, skip upload'
    )
    parser.add_argument(
        '--upload-only',
        action='store_true',
        help='Only run uploader, skip scrape'
    )
    
    args = parser.parse_args()
    
    logger.info("=" * 60)
    logger.info("OPTIBOT DAILY JOB STARTED")
    logger.info(f"Time: {datetime.now(timezone.utc).isoformat()}")
    logger.info(f"Options: full_scrape={args.full_scrape}, force_upload={args.force_upload}")
    logger.info("=" * 60)
    
    scrape_stats = {}
    upload_result = {}
    
    try:
        # Step 1: Scrape articles
        if not args.upload_only:
            scrape_stats = run_scraper(full_scrape=args.full_scrape)
        else:
            logger.info("Skipping scrape (--upload-only)")
            scrape_stats = {'skipped': 'upload-only mode'}
        
        # Step 2: Upload to vector store
        if not args.scrape_only:
            # Only upload if there were changes or force upload
            changes = scrape_stats.get('added', 0) + scrape_stats.get('updated', 0)
            
            if changes > 0 or args.force_upload or args.upload_only:
                upload_result = run_uploader(force_upload=args.force_upload)
            else:
                logger.info("No changes detected - skipping upload")
                upload_result = {'skipped': 'no changes'}
        else:
            logger.info("Skipping upload (--scrape-only)")
            upload_result = {'skipped': 'scrape-only mode'}
        
        # Save summary
        summary = save_job_summary(scrape_stats, upload_result)
        
        # Determine exit code
        scrape_errors = scrape_stats.get('errors', 0) if isinstance(scrape_stats, dict) else 0
        upload_errors = upload_result.get('stats', {}).get('errors', 0) if isinstance(upload_result, dict) else 0
        
        if scrape_errors > 0 or upload_errors > 0 or 'error' in upload_result:
            logger.warning("Job completed with errors")
            return 1
        
        logger.info("Job completed successfully")
        return 0
        
    except Exception as e:
        logger.exception(f"Job failed with exception: {e}")
        return 1


if __name__ == '__main__':
    sys.exit(main())
