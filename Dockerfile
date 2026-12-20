# Use official Playwright Python image containing pre-configured browser dependencies
FROM mcr.microsoft.com/playwright/python:v1.44.0-jammy

# Prevent Python from writing pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Copy dependency definition
COPY pyproject.toml .

# Install package dependencies
RUN pip install --no-cache-dir .

# Install chromium browser binary for Playwright
RUN playwright install chromium

# Copy application source directories
COPY coordinator/ coordinator/
COPY render/ render/
COPY terminal_mirror/ terminal_mirror/
COPY playback/ playback/

# Create directory for audio cache and configure environment variable
RUN mkdir -p /app/audio-cache
ENV LOCAL_AUDIO_CACHE=/app/audio-cache

# Expose coordinator API port
EXPOSE 8000

# Start coordinator FastAPI server
CMD ["uvicorn", "coordinator.main:app", "--host", "0.0.0.0", "--port", "8000"]
