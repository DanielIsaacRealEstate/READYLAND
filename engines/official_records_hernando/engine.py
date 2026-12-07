"""READYLAND official records engine - Hernando County, FL (landmark). All logic: engines\\_orlib."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))                    # engines\\  (for _orlib)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))   # READYLAND\\ (for core)
from _orlib.run import main
if __name__ == "__main__":
    sys.exit(main("hernando", HERE))
