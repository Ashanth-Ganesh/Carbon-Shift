"""Regenerate the bundled synthetic CSV."""
from carbonshift.config import load_settings
from carbonshift.demo import generate_demo

if __name__ == "__main__":
    generate_demo(load_settings().demo_file)
