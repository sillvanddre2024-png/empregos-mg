#!/usr/bin/env python3
on:
  schedule:
    - cron: '0 */6 * * *'
  workflow_dispatch:
permissions:
  contents: write
jobs:
  coletar:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: python coletor/coletar.py
      - name: Salvar vagas.json
        run: |
          git config user.name "coletor"
          git config user.email "coletor@users.noreply.github.com"
          git add vagas.json
          git diff --cached --quiet || (git commit -m "Atualiza vagas" && git push)
