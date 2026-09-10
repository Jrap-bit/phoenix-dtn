Last login: Fri Aug 28 19:55:21 on ttys000

 ~                                                                            ✔  8272  23:37:37
 $ cd ~/Programming/Masters/ACN

 ~/Programming/Masters/ACN   main ?                                         ✔  8273  23:37:58
 $ git pull https://github.com/Jrap-bit/phoenix-dtn.git
remote: Enumerating objects: 4, done.
remote: Counting objects: 100% (4/4), done.
remote: Compressing objects: 100% (4/4), done.
remote: Total 4 (delta 0), reused 0 (delta 0), pack-reused 0 (from 0)
Unpacking objects: 100% (4/4), 2.82 KiB | 578.00 KiB/s, done.
From https://github.com/Jrap-bit/phoenix-dtn
 * branch            HEAD       -> FETCH_HEAD

 ~/Programming/Masters/ACN   main ?                                         ✔  8274  23:38:11
 $ cd ~/Programming/Masters/ACN

 ~/Programming/Masters/ACN                                                    ✔  8275  23:38:34
 $ git clone https://github.com/Jrap-bit/phoenix-dtn.git
Cloning into 'phoenix-dtn'...
remote: Enumerating objects: 4, done.
remote: Counting objects: 100% (4/4), done.
remote: Compressing objects: 100% (4/4), done.
remote: Total 4 (delta 0), reused 0 (delta 0), pack-reused 0 (from 0)
Receiving objects: 100% (4/4), done.

 ~/Programming/Masters/ACN                                                    ✔  8276  23:38:40
 $ cd phoenix-dtn

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8277  23:38:46
 $ git remote -v
origin	https://github.com/Jrap-bit/phoenix-dtn.git (fetch)
origin	https://github.com/Jrap-bit/phoenix-dtn.git (push)

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8278  23:39:05
 $ git status
On branch main
Your branch is up to date with 'origin/main'.

nothing to commit, working tree clean

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8279  23:39:15
 $ git switch -c chore/uv-project-setup
Switched to a new branch 'chore/uv-project-setup'

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup             ✔  8280  23:41:07
 $ uv init --bare --name phoenix-dtn
Initialized project `phoenix-dtn`

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8281  23:41:19
 $ uv python install 3.14
Python 3.14 is already installed

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8282  23:41:40
 $ uv python pin 3.14
Pinned `.python-version` to `3.14`

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8283  23:41:45
 $ uv python find
/Users/parjanyapandey/.local/share/uv/python/cpython-3.14-macos-aarch64-none/bin/python3.14

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8284  23:41:50
 $ uv run python --version
Using CPython 3.14.7
Creating virtual environment at: .venv
Python 3.14.7

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8285  23:41:55
 $ uv add --dev pytest pytest-asyncio ruff
Resolved 9 packages in 1.70s
Prepared 5 packages in 2.34s
Installed 7 packages in 25ms
 + iniconfig==2.3.0
 + packaging==26.3
 + pluggy==1.6.0
 + pygments==2.21.0
 + pytest==9.1.1
 + pytest-asyncio==1.4.0
 + ruff==0.16.7

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8286  23:42:14
 $ uv sync
Resolved 9 packages in 38ms
  × Failed to build `phoenix-dtn @ file:///Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn`
  ├─▶ The build backend returned an error
  ╰─▶ Call to `setuptools.build_meta.build_editable` failed (exit status: 1)

      [stdout]
      running egg_info

      [stderr]
      error: error in 'egg_base' option: 'src' does not exist or is not a directory


hint: Build failures usually indicate a problem with the package or the build environment

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?         1 ↵  8287  23:46:27
 $ uv run pytest
  × Failed to build `phoenix-dtn @ file:///Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn`
  ├─▶ The build backend returned an error
  ╰─▶ Call to `setuptools.build_meta.build_editable` failed (exit status: 1)

      [stdout]
      running egg_info

      [stderr]
      error: error in 'egg_base' option: 'src' does not exist or is not a directory


hint: Build failures usually indicate a problem with the package or the build environment

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?         1 ↵  8288  23:46:36
 $ uv tree
Resolved 9 packages in 17ms
phoenix-dtn v0.1.0
├── pytest v9.1.1 (group: dev)
│   ├── iniconfig v2.3.0
│   ├── packaging v26.3
│   ├── pluggy v1.6.0
│   └── pygments v2.21.0
├── pytest-asyncio v1.4.0 (group: dev)
│   └── pytest v9.1.1 (*)
└── ruff v0.16.7 (group: dev)
(*) Package tree already displayed

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8289  23:47:41
 $ uv run pytest --version
  × Failed to build `phoenix-dtn @ file:///Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn`
  ├─▶ The build backend returned an error
  ╰─▶ Call to `setuptools.build_meta.build_editable` failed (exit status: 1)

      [stdout]
      running egg_info

      [stderr]
      error: error in 'egg_base' option: 'src' does not exist or is not a directory


hint: Build failures usually indicate a problem with the package or the build environment

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?         1 ↵  8290  23:47:49
 $ mkdir -p src/phoenix/core
mkdir -p src/phoenix/routing
mkdir -p src/phoenix/simulator
mkdir -p src/phoenix/experiments
mkdir -p tests/core
mkdir -p tests/integration
mkdir -p scenarios
mkdir -p docs

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8291  23:48:04
 $ touch src/phoenix/__init__.py
touch src/phoenix/core/__init__.py
touch src/phoenix/routing/__init__.py
touch src/phoenix/simulator/__init__.py
touch src/phoenix/experiments/__init__.py
touch tests/__init__.py
touch docs/interfaces.md

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8292  23:48:10
 $ uv tree
Resolved 9 packages in 17ms
phoenix-dtn v0.1.0
├── pytest v9.1.1 (group: dev)
│   ├── iniconfig v2.3.0
│   ├── packaging v26.3
│   ├── pluggy v1.6.0
│   └── pygments v2.21.0
├── pytest-asyncio v1.4.0 (group: dev)
│   └── pytest v9.1.1 (*)
└── ruff v0.16.7 (group: dev)
(*) Package tree already displayed

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8293  23:48:16
 $ uv sync
Resolved 9 packages in 7ms
      Built phoenix-dtn @ file:///Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn          Prepared 1 package in 535ms
Installed 1 package in 1ms
 + phoenix-dtn==0.1.0 (from file:///Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn)

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8294  23:48:35
 $ uv run pytest
======================================= test session starts ========================================
platform darwin -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: /Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn
configfile: pyproject.toml
testpaths: tests
plugins: asyncio-1.4.0
asyncio: mode=Mode.AUTO, debug=False, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
collected 0 items

====================================== no tests ran in 0.00s =======================================

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?         5 ↵  8295  23:48:42
 $ uv run ruff check .
All checks passed!

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8296  23:48:48
 $ git status
On branch chore/uv-project-setup
Untracked files:
  (use "git add <file>..." to include in what will be committed)
	.python-version
	docs/
	pyproject.toml
	src/
	tests/
	uv.lock

nothing added to commit but untracked files present (use "git add" to track)

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8297  23:49:29
 $ uv run python -c "import phoenix; print('Phoenix import successful')"
Phoenix import successful

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ?           ✔  8298  00:07:21
 $ git add .python-version
git add pyproject.toml
git add uv.lock
git add .gitignore
git add src tests docs scenarios


 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ✚           ✔  8299  00:08:00
 $ git status
On branch chore/uv-project-setup
Changes to be committed:
  (use "git restore --staged <file>..." to unstage)
	new file:   .python-version
	new file:   docs/interfaces.md
	new file:   pyproject.toml
	new file:   src/phoenix/__init__.py
	new file:   src/phoenix/core/__init__.py
	new file:   src/phoenix/experiments/__init__.py
	new file:   src/phoenix/routing/__init__.py
	new file:   src/phoenix/simulator/__init__.py
	new file:   tests/__init__.py
	new file:   uv.lock


 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup ✚           ✔  8300  00:08:03
 $ git commit -m "chore: configure Phoenix project with uv"

[chore/uv-project-setup db810cd] chore: configure Phoenix project with uv
 10 files changed, 152 insertions(+)
 create mode 100644 .python-version
 create mode 100644 docs/interfaces.md
 create mode 100644 pyproject.toml
 create mode 100644 src/phoenix/__init__.py
 create mode 100644 src/phoenix/core/__init__.py
 create mode 100644 src/phoenix/experiments/__init__.py
 create mode 100644 src/phoenix/routing/__init__.py
 create mode 100644 src/phoenix/simulator/__init__.py
 create mode 100644 tests/__init__.py
 create mode 100644 uv.lock

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup             ✔  8301  00:08:10
 $ git push -u origin chore/uv-project-setup
Enumerating objects: 11, done.
Counting objects: 100% (11/11), done.
Delta compression using up to 10 threads
Compressing objects: 100% (5/5), done.
Writing objects: 100% (10/10), 4.95 KiB | 4.96 MiB/s, done.
Total 10 (delta 0), reused 0 (delta 0), pack-reused 0 (from 0)
remote:
remote: Create a pull request for 'chore/uv-project-setup' on GitHub by visiting:
remote:      https://github.com/Jrap-bit/phoenix-dtn/pull/new/chore/uv-project-setup
remote:
To https://github.com/Jrap-bit/phoenix-dtn.git
 * [new branch]      chore/uv-project-setup -> chore/uv-project-setup
branch 'chore/uv-project-setup' set up to track 'origin/chore/uv-project-setup'.

 ~/Programming/Masters/ACN/phoenix-dtn   chore/uv-project-setup             ✔  8302  00:08:18
 $ git switch main

Switched to branch 'main'
Your branch is up to date with 'origin/main'.

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8303  00:12:28
 $ git pull --ff-only

remote: Enumerating objects: 1, done.
remote: Counting objects: 100% (1/1), done.
remote: Total 1 (delta 0), reused 0 (delta 0), pack-reused 0 (from 0)
Unpacking objects: 100% (1/1), 933 bytes | 233.00 KiB/s, done.
From https://github.com/Jrap-bit/phoenix-dtn
   1969e36..9b906ca  main       -> origin/main
Updating 1969e36..9b906ca
Fast-forward
 .python-version                     |   1 +
 docs/interfaces.md                  |   0
 pyproject.toml                      |  29 ++++++++++++++
 src/phoenix/__init__.py             |   0
 src/phoenix/core/__init__.py        |   0
 src/phoenix/experiments/__init__.py |   0
 src/phoenix/routing/__init__.py     |   0
 src/phoenix/simulator/__init__.py   |   0
 tests/__init__.py                   |   0
 uv.lock                             | 122 ++++++++++++++++++++++++++++++++++++++++++++++++++++++++
 10 files changed, 152 insertions(+)
 create mode 100644 .python-version
  UW PICO 5.09                                     New Buffer









































                                          [ Read 1 line ]
^G Get Help     ^O WriteOut     ^R Read File    ^Y Prev Pg      ^K Cut Text     ^C Cur Pos
^X Exit         ^J Justify      ^W Where is     ^V Next Pg      ^U UnCut Text   ^T To Spell
 create mode 100644 docs/interfaces.md
 create mode 100644 pyproject.toml
 create mode 100644 src/phoenix/__init__.py
 create mode 100644 src/phoenix/core/__init__.py
 create mode 100644 src/phoenix/experiments/__init__.py
 create mode 100644 src/phoenix/routing/__init__.py
 create mode 100644 src/phoenix/simulator/__init__.py
 create mode 100644 tests/__init__.py
 create mode 100644 uv.lock

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8304  00:12:35
 $ git status
On branch main
Your branch is up to date with 'origin/main'.

nothing to commit, working tree clean

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8305  00:12:41
 $ cat .python-version
3.14

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8306  00:12:48
 $ grep "requires-python" pyproject.toml
requires-python = ">=3.14,<3.15"

 ~/Programming/Masters/ACN/phoenix-dtn   main                               ✔  8307  00:12:54
 $ uv run python --version
      Built phoenix-dtn @ file:///Users/parjanyapandey/Programming/Masters/ACN/phoenix-dtn          Uninstalled 1 package in 0.92ms
Installed 1 package in 1ms
Python 3.14.7

  UW PICO 5.09                                     New Buffer









































                                          [ Read 2 lines ]
^G Get Help     ^O WriteOut     ^R Read File    ^Y Prev Pg      ^K Cut Text     ^C Cur Pos
^X Exit         ^J Justify      ^W Where is     ^V Next Pg      ^U UnCut Text   ^T To Spell
  UW PICO 5.09                                  File: README.md

# phoenix-dtn
Disruption-tolerant networking system with baseline routing protocols







































^G Get Help     ^O WriteOut     ^R Read File    ^Y Prev Pg      ^K Cut Text     ^C Cur Pos
^X Exit         ^J Justify      ^W Where is     ^V Next Pg      ^U UnCut Text   ^T To Spell
