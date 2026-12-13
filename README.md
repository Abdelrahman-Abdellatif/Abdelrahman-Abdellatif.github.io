# abdelrahman-abdellatif.github.io

Personal website of Abdelrahman Abdellatif — Embedded Systems, Embedded Linux and Robotics.

Live at **https://abdelrahman-abdellatif.github.io**

The whole site is a single self-contained `index.html` (HTML, CSS and JavaScript, no build step), served by GitHub Pages.

- Red capsule: Embedded Systems & Embedded Linux (boot log, Yocto layers, protocol lab, debug journal)
- Blue capsule: Robotics & ROS 2 (ros2 launch intro, lab robot Q&A, swarm UAV mission demo)
- Overview: skills, timeline and contact

## Blog

Posts live in `posts/` as Markdown files with a small front-matter block (title, series, part, date, slug, tags, chain, description).
`python3 build.py --og` turns them into `blog/index.html` and `blog/<slug>/index.html`, plus a LinkedIn preview image `blog/<slug>/og.png`.
The generated HTML is committed, so GitHub Pages serves it as-is with no build step on GitHub.
