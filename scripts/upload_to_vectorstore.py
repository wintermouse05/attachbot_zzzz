#!/usr/bin/env python3
"""
Upload Markdown files to OpenAI Vector Store

This script uploads the scraped markdown articles to OpenAI's Vector Store
for use with the OptiBot Assistant.

Compatible with OpenAI SDK 2.x
"""

import os
import json
import logging
import hashlib
import time
from pathlib import Path
from datetime import datetime
from typing import Optional, List

from openai import OpenAI
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/upload.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Constants
ARTICLES_DIR = Path("articles")
METADATA_FILE = Path("logs/article_metadata.json")
UPLOAD_LOG_FILE = Path("logs/upload_metadata.json")

# Vector Store and Assistant names
VECTOR_STORE_NAME = "OptiSigns Support Articles"
ASSISTANT_NAME = "OptiBot"

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""


class VectorStoreUploader:
    """Upload markdown files to OpenAI Vector Store."""
    
    def __init__(self):
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable is required")
        
        self.client = OpenAI(api_key=api_key)
        self.upload_metadata = self._load_upload_metadata()
        
        # Stats
        self.stats = {
            'uploaded': 0,
            'skipped': 0,
            'errors': 0,
            'total_files': 0
        }
    
    def _load_upload_metadata(self) -> dict:
        """Load existing upload metadata."""
        if UPLOAD_LOG_FILE.exists():
            try:
                with open(UPLOAD_LOG_FILE) as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Could not load upload metadata: {e}")
        return {
            'vector_store_id': None,
            'assistant_id': None,
            'files': {},
            'last_upload': None
        }
    
    def _save_upload_metadata(self):
        """Save upload metadata."""
        UPLOAD_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        self.upload_metadata['last_upload'] = datetime.utcnow().isoformat()
        with open(UPLOAD_LOG_FILE, 'w') as f:
            json.dump(self.upload_metadata, f, indent=2)
    
    def get_file_hash(self, filepath: Path) -> str:
        """Get hash of file content for change detection."""
        with open(filepath, 'rb') as f:
            return hashlib.md5(f.read()).hexdigest()
    
    def upload_file(self, filepath: Path) -> Optional[str]:
        """Upload a single file to OpenAI and return file ID."""
        try:
            with open(filepath, 'rb') as f:
                response = self.client.files.create(
                    file=f,
                    purpose='assistants'
                )
            logger.info(f"Uploaded file: {filepath.name} -> {response.id}")
            return response.id
        except Exception as e:
            logger.error(f"Error uploading {filepath.name}: {e}")
            return None
    
    def create_vector_store_with_files(self, file_ids: List[str]) -> Optional[str]:
        """Create a vector store and add files using the files API."""
        try:
            # Create vector store via API
            # Note: Using direct API call since SDK might not have vector_stores
            import httpx
            
            headers = {
                "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
                "Content-Type": "application/json",
                "OpenAI-Beta": "assistants=v2"
            }
            
            # Create vector store
            response = httpx.post(
                "https://api.openai.com/v1/vector_stores",
                headers=headers,
                json={"name": VECTOR_STORE_NAME},
                timeout=60.0
            )
            response.raise_for_status()
            vector_store = response.json()
            vector_store_id = vector_store['id']
            logger.info(f"Created vector store: {vector_store_id}")
            
            # Add files to vector store in batches
            batch_size = 20
            for i in range(0, len(file_ids), batch_size):
                batch = file_ids[i:i+batch_size]
                logger.info(f"Adding batch {i//batch_size + 1} ({len(batch)} files) to vector store...")
                
                batch_response = httpx.post(
                    f"https://api.openai.com/v1/vector_stores/{vector_store_id}/file_batches",
                    headers=headers,
                    json={"file_ids": batch},
                    timeout=120.0
                )
                batch_response.raise_for_status()
                batch_data = batch_response.json()
                batch_id = batch_data['id']
                
                # Wait for batch to complete
                while True:
                    status_response = httpx.get(
                        f"https://api.openai.com/v1/vector_stores/{vector_store_id}/file_batches/{batch_id}",
                        headers=headers,
                        timeout=30.0
                    )
                    status_data = status_response.json()
                    status = status_data.get('status')
                    
                    if status == 'completed':
                        logger.info(f"Batch {batch_id} completed")
                        break
                    elif status in ['failed', 'cancelled']:
                        logger.error(f"Batch {batch_id} {status}")
                        break
                    else:
                        logger.info(f"Batch {batch_id} status: {status}, waiting...")
                        time.sleep(2)
            
            return vector_store_id
            
        except Exception as e:
            logger.error(f"Error creating vector store: {e}")
            return None
    
    def create_assistant(self, vector_store_id: str) -> Optional[str]:
        """Create or update the OptiBot assistant."""
        try:
            existing_id = self.upload_metadata.get('assistant_id')
            
            if existing_id:
                try:
                    # Update existing assistant
                    assistant = self.client.beta.assistants.update(
                        assistant_id=existing_id,
                        name=ASSISTANT_NAME,
                        instructions=SYSTEM_PROMPT,
                        model="gpt-4o",
                        tools=[{"type": "file_search"}],
                        tool_resources={
                            "file_search": {
                                "vector_store_ids": [vector_store_id]
                            }
                        }
                    )
                    logger.info(f"Updated assistant: {assistant.id}")
                    return assistant.id
                except Exception as e:
                    logger.warning(f"Could not update assistant: {e}")
            
            # Create new assistant
            assistant = self.client.beta.assistants.create(
                name=ASSISTANT_NAME,
                instructions=SYSTEM_PROMPT,
                model="gpt-4o",
                tools=[{"type": "file_search"}],
                tool_resources={
                    "file_search": {
                        "vector_store_ids": [vector_store_id]
                    }
                }
            )
            
            logger.info(f"Created assistant: {assistant.id}")
            return assistant.id
            
        except Exception as e:
            logger.error(f"Error creating assistant: {e}")
            return None
    
    def upload_all(self, force: bool = False, create_assistant: bool = False):
        """Upload all markdown files to vector store."""
        logger.info("Starting upload to OpenAI Vector Store...")
        
        # Get all markdown files
        md_files = list(ARTICLES_DIR.glob("*.md"))
        self.stats['total_files'] = len(md_files)
        
        logger.info(f"Found {len(md_files)} markdown files to process")
        
        uploaded_files = self.upload_metadata.get('files', {})
        new_file_ids = []
        
        for i, filepath in enumerate(md_files, 1):
            filename = filepath.name
            file_hash = self.get_file_hash(filepath)
            
            # Check if file was already uploaded and unchanged
            if not force and filename in uploaded_files:
                if uploaded_files[filename].get('hash') == file_hash:
                    logger.debug(f"Skipping unchanged file: {filename}")
                    self.stats['skipped'] += 1
                    # Still need the file_id for vector store
                    existing_file_id = uploaded_files[filename].get('file_id')
                    if existing_file_id:
                        new_file_ids.append(existing_file_id)
                    continue
            
            logger.info(f"Uploading {i}/{len(md_files)}: {filename}")
            
            # Upload file
            file_id = self.upload_file(filepath)
            if not file_id:
                self.stats['errors'] += 1
                continue
            
            new_file_ids.append(file_id)
            uploaded_files[filename] = {
                'file_id': file_id,
                'hash': file_hash,
                'uploaded_at': datetime.utcnow().isoformat()
            }
            self.stats['uploaded'] += 1
        
        self.upload_metadata['files'] = uploaded_files
        
        # Create vector store with all files
        if new_file_ids:
            logger.info(f"Creating vector store with {len(new_file_ids)} files...")
            vector_store_id = self.create_vector_store_with_files(new_file_ids)
            
            if vector_store_id:
                self.upload_metadata['vector_store_id'] = vector_store_id
                
                # Create assistant if requested
                if create_assistant:
                    assistant_id = self.create_assistant(vector_store_id)
                    if assistant_id:
                        self.upload_metadata['assistant_id'] = assistant_id
        
        # Save metadata
        self._save_upload_metadata()
        
        # Print summary
        self._print_summary()
    
    def _print_summary(self):
        """Print upload summary."""
        logger.info("=" * 50)
        logger.info("UPLOAD COMPLETE")
        logger.info("=" * 50)
        logger.info(f"Total files:     {self.stats['total_files']}")
        logger.info(f"Uploaded:        {self.stats['uploaded']}")
        logger.info(f"Skipped:         {self.stats['skipped']}")
        logger.info(f"Errors:          {self.stats['errors']}")
        
        if self.upload_metadata.get('vector_store_id'):
            logger.info(f"Vector Store ID: {self.upload_metadata['vector_store_id']}")
        if self.upload_metadata.get('assistant_id'):
            logger.info(f"Assistant ID:    {self.upload_metadata['assistant_id']}")
        
        logger.info("=" * 50)
        
        # Also log to JSON for easy parsing
        summary = {
            'vector_store_id': self.upload_metadata.get('vector_store_id'),
            'assistant_id': self.upload_metadata.get('assistant_id'),
            'stats': self.stats,
            'timestamp': datetime.utcnow().isoformat()
        }
        logger.info(f"Summary JSON: {json.dumps(summary)}")


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Upload articles to OpenAI Vector Store')
    parser.add_argument('--force', action='store_true', help='Force re-upload all files')
    parser.add_argument('--create-assistant', action='store_true', help='Create/update the assistant')
    args = parser.parse_args()
    
    # Upload files
    uploader = VectorStoreUploader()
    uploader.upload_all(force=args.force, create_assistant=args.create_assistant)
    
    return 0 if uploader.stats['errors'] == 0 else 1


if __name__ == '__main__':
    exit(main())
