# What comes next

The base is set up. This is what it can't do yet, and the order to fix it in.

## Known gaps

- Everything shares one SQLite file, so the engine itself runs on one computer. Workers can be anywhere.
- The Python worker can't force a stuck task to stop. The step goes to another worker, but the first one keeps going.
- There is no encryption built in. It needs a web server in front of it.
- The workflow editor is text with a live picture. You can't drag steps around yet.
- A workflow can't start another workflow, or repeat a step for each item in a list.
- The web pages have no automatic tests. They have been checked by hand.

## The plan

1. **A worker in Rust.** One small program that runs on any computer, runs commands as steps, and really stops them when their time is up. Done when a stuck command is killed on time and nothing it started is left running.
2. **PostgreSQL.** So the engine can run on several computers. Done when the same tests pass on both databases, and killing one server in the middle of a job loses nothing.
3. **One step for each item in a list.** Such as one step for each file in a folder. Done when a list of 1,000 items survives a crash halfway.
4. **A visual editor.** Drag steps, draw lines between them, and see mistakes as you go.
5. **Finding trouble early.** A warning when steps wait too long or a workflow keeps failing.
