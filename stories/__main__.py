"""Print the story text of one match, to read and judge it.

Usage:
    python -m stories 1181768
"""

import sys

from ingest.db import connect
from stories.read_match import read_match
from stories.write_text import write_chunks


def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        raise SystemExit("Give one match id, for example: python -m stories 1181768")

    with connect() as connection:
        connection.read_only = True
        found = read_match(connection, int(sys.argv[1]))
    if found is None:
        raise SystemExit(f"There is no match with id {sys.argv[1]}.")

    for chunk in write_chunks(*found):
        print(f"=== {chunk.title}\n{chunk.text}\n")


if __name__ == "__main__":
    main()
