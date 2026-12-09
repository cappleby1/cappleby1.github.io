# Catlog

Posts for [cappleby.online/catlog](https://cappleby.online/catlog/). Jekyll skips this folder (it starts with `_`), so
nothing here is served. `build.py` turns it into `catlog/`, `catlog/feed.xml` and the marked Catlog blocks in
`sitemap.xml` and `llms.txt`. The **Build Catlog** workflow runs it on every push that touches this folder and commits
the result, so pushing a post publishes it.

`catlog/` is rewritten on every build: never edit it by hand.

## Writing a post

Add `posts/YYYY-MM-DD-some-slug.md`. The date in the name is the post date and the rest is its address
(`/catlog/some-slug/`).

```markdown
---
title: Plans that never move: testing 532 running plans at once
summary: One or two sentences for the cards, the feed and link previews.
tag: waymark
---
The post, in Markdown.
```

| Field | |
|---|---|
| `title`, `summary`, `tag` | Needed. Tags: `little-line`, `waymark`, `pulse`, `home-server`, `watch`, `mac`, `games`, `site` (add more in `TAGS` in `build.py`). Little Line and Waymark posts get a "Try it" card. |
| `date` | To override the date in the file name. |
| `time` | `HH:MM`, so posts from the same day show newest first. Catlog Desk adds it when publishing. |
| `updated` | Shows "Updated …" after a real change. |
| `image`, `image_alt` | The post's picture for the front page and link previews, e.g. `img/waymark-setup.jpg`. Otherwise the project's picture is used. |
| `draft: true` | Not published. Drafts still show in `--preview`. |
| `slug` | To give the address a different name from the file. |
| `allow` | Skips a privacy check by name (see below), e.g. `allow: email`. Only for something that is safe to publish. |

- **Headings** start at `##` (the title is the page's only `#`).
- **Code:** fenced blocks with a language (` ```js `, ` ```python `, ` ```bash `) are coloured at build time and get a Copy button.
- **Pictures:** put them in `img/` (lower case, no spaces; .jpg, .png, .gif, .webp or .svg) and give each its own line:
  `![what it shows](img/name.jpg "Optional caption")`. The build removes camera, time and location data from the copy it
  publishes. Pictures on other sites aren't allowed.
- **Tables** scroll sideways on phones by themselves.
- **Notes for Claude:** where a picture or some code would help, write a note on a line of its own:
  `[image: the Waymark setup screen]` or `[code: the golden test loop]`. Claude swaps each one for the real thing.
  `--preview` shows notes as dashed boxes, and the real build won't publish a post that still has one.

## Before you publish

The build refuses a post containing anything that looks like a token or key (`token`), a `SOMETHING_PIN=` style secret
(`secret`), a private or Tailscale IP address (`private-ip`), a tailnet or `homeserver` address (`tailnet`), or an email
address (`email`). It can't spot these, so check them yourself:

- No real Garmin or health numbers, in text or screenshots. Pulse pictures use made-up sample data.
- No `.env` contents or PINs, even old ones.

## Building by hand

```bash
python3 -m venv /tmp/catlog-venv
/tmp/catlog-venv/bin/pip install --require-hashes --only-binary :all: -r _catlog/requirements.txt
/tmp/catlog-venv/bin/python _catlog/build.py --preview /tmp/catlog-preview   # drafts included
python3 -m http.server -d /tmp/catlog-preview                               # then open localhost:8000/catlog/
/tmp/catlog-venv/bin/python _catlog/build.py          # build for real (the workflow does this on push)
/tmp/catlog-venv/bin/python _catlog/build.py --check  # is the built Catlog up to date?
```

The packages in `requirements.txt` are pinned with hashes. Read the changes before bumping them, and pick releases at
least two weeks old.
