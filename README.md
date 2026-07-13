# Twitter Bot

Python/Selenium bot that logs into X, loads the local Old Twitter extension, reads tweets, and generates replies with OpenAI plus Azure Computer Vision image descriptions.

## Setup

Install the Python dependencies:

```powershell
pip install -r requirements.txt
```

Fill in the placeholders in `bot.py` before running:

```text
INSERT OPENAI API KEY HERE
INSERT AZURE API KEY HERE
INSERT AZURE ENDPOINT HERE
INSERT USERNAME HERE
INSERT PASSWORD HERE
```

The bot's reply style is controlled by the system prompt in `chatgpt_response()` inside `bot.py`. Change that prompt if you want a different personality or tone.

Run the bot:

```powershell
python bot.py
```

Or click on the file and open it with Python.

## Extension

The bot loads the unpacked extension from:

```text
oldtwitter\
```

Keep that folder in the repo.

When startup succeeds, the console prints the extension ID and folder:

```text
loaded extension <id> from ...\oldtwitter
```

## Notes

`replied_tweets.txt` is local runtime data and is ignored by Git.
