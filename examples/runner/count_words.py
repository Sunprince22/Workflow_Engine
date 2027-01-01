"""A command that works as a step: JSON comes in, JSON goes out."""
import json
import sys

text = json.load(sys.stdin.buffer)["text"]
json.dump({"words": len(text.split())}, sys.stdout)
