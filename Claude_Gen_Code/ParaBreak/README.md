I wrote `transcript_to_markdown.py`, and it handles both kinds of file from this conversation. I ran it on both uploads and it produced the same results as before: 85 paragraphs for the first transcript and 100 for the second. I only checked the start of each output.

It picks the method itself by checking how much sentence punctuation the text has. You can force one with `--mode`.

- **Punctuated text** (like your first file): it splits into sentences and groups them into paragraphs. Breaks fall after short replies like "Right." or "Yeah.", which mark a speaker change. They also fall before openers like "But", "So" and "Now".
- **Unpunctuated captions** (like your second file): it scores where the vocabulary shifts and snaps breaks to cues like "so", "okay" and "thank you". It avoids breaking after words like "the", "of" and "and".

It also removes `# Transcript` headings and `- **[00:02]**` timestamp markers from the body. The first timestamp goes into a note under the title.

The words stay as they were. The only change is that unpunctuated mode capitalizes the first word of each paragraph.

It needs only Python 3.8 or later:

```
python transcript_to_markdown.py INPUT.txt -o OUTPUT.md --title "My Title"
python transcript_to_markdown.py captions.md --speakers "Daniel,Jack,Sunny"
python transcript_to_markdown.py captions.md --min-words 60 --max-words 180
```

The `--speakers` option marks names as likely paragraph starts. The `--min-words`, `--max-words` and `--target-words` options control paragraph length in unpunctuated mode, and `--min-chars` does the same in punctuated mode.

If you leave out `-o`, it writes `INPUT.paragraphs.md` next to the input file.
