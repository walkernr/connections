import os

# Ensure unit tests run cleanly from any working directory even without a root .env file.
os.environ.setdefault("GCLOUD_PROJECT", "test-project")
