"""Start the offline GF1 server:  python run.py"""
from gfserver import app

if __name__ == "__main__":
    app.setup_logging()
    app.serve()
