# ENV=$(HOME)/pyenv/mm
ENV=/usr/local/devtools/miniconda/envs/pydata1
PYTHON=$(ENV)/bin/python

STAGE=../dckc.github.io

build-gh-pages:
	(cd $(STAGE); rm -rf *)
	rm -rf build
	$(PYTHON) site build
	cp -r build/* $(STAGE)/
	(cd $(STAGE); git status)

.ipynb.md:
	$(ENV)/bin/jupyter-nbconvert --to markdown $<
	# $(PYTHON) static/code/ipynb_pub/mm_ipy.py $< $@

.PHONY: build timeline

.SUFFIXES: .ipynb .md

timeline: resume/timeline.svg resume/timeline-simple.svg ## career timeline charts, from the h-resume

TIMELINE_DEPS=resume/index.html resume/timeline.json tools/timeline.py tools/hresume.py

resume/timeline.svg: $(TIMELINE_DEPS)
	python3 tools/timeline.py resume/timeline.json resume/index.html >$@

resume/timeline-simple.svg: $(TIMELINE_DEPS)
	python3 tools/timeline.py --simple resume/timeline.json resume/index.html >$@
