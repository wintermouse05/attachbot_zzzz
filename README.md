# OptiBot Mini-Clone

A customer support chatbot that scrapes articles from OptiSigns support documentation and uses OpenAI's Assistant API with Vector Store for intelligent Q&A.

## Features

- 🕷️ **Web Scraper**: Automatically scrapes support articles from support.optisigns.com
- 📝 **Markdown Conversion**: Converts HTML articles to clean Markdown format
- 🔄 **Delta Detection**: Only uploads new/updated articles using content hashing
- 🤖 **OpenAI Integration**: Uses GPT-4o with file_search for accurate responses
- 🐳 **Docker Ready**: Containerized for easy deployment
- ⏰ **Daily Job**: Designed to run as a scheduled task (cron/DigitalOcean App Platform)

## Quick Start

### Prerequisites

- Python 3.12+
- OpenAI API key

### Local Setup

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd <repo-name>
   ```

2. **Create virtual environment**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment**
   ```bash
   cp .env.sample .env
   # Edit .env and add your OPENAI_API_KEY
   ```

5. **Run the job**
   ```bash
   python main.py
   ```

### Docker

Build and run with Docker:

```bash
# Build the image
docker build -t optibot-scraper .

# Run the job
docker run -e OPENAI_API_KEY=sk-your-key-here optibot-scraper

# Run with options
docker run -e OPENAI_API_KEY=sk-your-key-here optibot-scraper --force-upload
```

## Usage

### Command Line Options

```bash
python main.py [OPTIONS]

Options:
  --full-scrape    Force re-scrape all articles (ignore cache)
  --force-upload   Force re-upload all files to vector store
  --scrape-only    Only run scraper, skip upload
  --upload-only    Only run uploader, skip scrape
```

### Individual Scripts

```bash
# Run scraper only
python scripts/scraper.py --limit 50

# Run uploader only  
python scripts/upload_to_vectorstore.py --create-assistant
```

## Project Structure

```
.
├── main.py                 # Main entry point for daily job
├── Dockerfile              # Container configuration
├── requirements.txt        # Python dependencies
├── .env.sample            # Environment template
├── scripts/
│   ├── scraper.py         # Article scraper
│   └── upload_to_vectorstore.py  # OpenAI uploader
├── articles/              # Scraped markdown files
└── logs/                  # Job logs and metadata
    ├── article_metadata.json    # Scrape state
    ├── upload_metadata.json     # Upload state
    └── job_history.jsonl        # Run history
```

## Deployment (DigitalOcean App Platform)

1. **Create a new App** on DigitalOcean App Platform
2. **Connect your GitHub repo**
3. **Configure as a Job** (not a web service)
4. **Set environment variables**:
   - `OPENAI_API_KEY`: Your OpenAI API key
5. **Set schedule**: Cron expression `0 0 * * *` (daily at midnight)

### Job Logs

After deployment, check job logs at:
- DigitalOcean Console → Apps → Your App → Jobs → View Logs

Or locally in `logs/` directory:
- `job_YYYYMMDD_HHMMSS.log` - Individual run logs
- `latest_job_summary.json` - Most recent run summary
- `job_history.jsonl` - All run summaries

## How It Works

### Scraping Strategy

1. **Discovery**: Crawls categories and sections from support.optisigns.com
2. **Extraction**: Fetches article content and extracts body HTML
3. **Conversion**: Converts HTML to clean Markdown using html2text
4. **Delta Detection**: Uses MD5 hash of content to detect changes

### Chunking Strategy

Files are uploaded as-is to OpenAI's Vector Store, which automatically handles chunking. Each Markdown file represents one complete article, preserving:
- Article title and URL
- Full content with formatting
- Images and links

### Vector Store

- **Model**: gpt-4o with file_search tool
- **Store Name**: "OptiSigns Support Articles"
- **Updates**: Only changed files are re-uploaded

## Assistant Configuration

The OptiBot assistant uses this system prompt:

```
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

## Sample Output

**Question**: "How do I add a YouTube video?"

**Response**: 
> To add a YouTube video to your OptiSigns display:
> 
> 1. Go to Files/Assets in your OptiSigns dashboard
> 2. Click "Add" and select "YouTube" from the apps
> 3. Paste your YouTube video URL
> 4. Configure playback settings (loop, mute, etc.)
> 5. Assign to your screen or playlist
>
> Article URL: https://support.optisigns.com/hc/en-us/articles/...

## Stats (Latest Run)

| Metric | Value |
|--------|-------|
| Articles Scraped | 40 |
| Files Uploaded | 40 |
| Vector Store ID | vs_695c1e955bbc8191b33c831a7710e750 |
| Assistant ID | asst_ZvN7RhrEpEL3SIiVdZxupVq8 |

## License

MIT
