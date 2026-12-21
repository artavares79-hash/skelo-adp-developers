import json
from . import discover

def main():
    print(json.dumps(discover(),indent=2))

if __name__ == "__main__":
    main()
