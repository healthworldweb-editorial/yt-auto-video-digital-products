# yt-auto-video-digital-products — Digital Products Editorial (مشروع الأتوميشن [15])

Fully automatic beginner how-to YouTube channel **Digital Products Editorial**. Runs forever on GitHub Actions with its own credentials, no Instinct or local machine needed. To stop it, disable the workflow or delete the repo.

## How it works
- `.github/workflows/daily.yml`: cron at the slot times (UTC 04:30,10:30,16:30) + manual dispatch.
- `content/topics.json`: 30 ordered topics plus the channel rules line. `make_video.py` takes the next `pending` topic, marks it `used` and appends `content/used.log`, commits and pushes BEFORE rendering (push failure aborts the run, so a topic can never repeat).
- Script via Gemini (own AI Studio project), voice via Gemini TTS, footage via Pixabay with committed fallback clips, upload via YouTube Data API with `publishAt` (schedule-ahead, buffer `BUFFER_DAYS` days, default 3).
- Cadence: `content/config.json` sets `start_date`; for the first 3 days only the first slot is used (1 video/day), after that all 3 slots (3 videos/day).
- One comment per video (see Comments below), no affiliate links on this channel, no Shorts. Each video is backed up as a GitHub release `v-<videoId>` (video.mp4, thumb.jpg, spec.json) for the nightly TeraBox sweep.
- When all topics are used the run exits quietly ("topics exhausted").

## Secrets (Settings > Secrets > Actions)
`GEMINI_API_KEY` (own AI Studio project), `PIXABAY_API_KEY`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (OAuth refresh token for this brand channel). Variables: `PRIVACY=public`, `SCHEDULE_AHEAD=1`, `BUFFER_DAYS=3`.

## Comments (owner rules 2026-12-20 and 2026-12-31)
Every video carries one comment, and its link is always one we can prove: the exact saved offer from `content/offers.json`, or an article of ours on one of the three approved sites (healthworldweb.com, healthysupplements.us, miaxxx.us). Nothing is ever composed or guessed.

- `comment_links.py` builds the text. Order is fixed: the link line first (the affiliate link when a topic has one, with the article line below it), the disclosure sentence as the very last line.
- For a `links=false` topic the comment is the matching article of ours. The catalog comes from the three sites' `post-sitemap.xml` (cached in `content/articles-cache.json`). A match needs the article to be mostly about a word the topic is about: at most four specific words in the article title, at least 60% of them in the topic title. Filler words alone never make a match.
- No suitable article means no comment and no guess: the reason is logged as `COMMENT RETRY: ...` and the slot is written to `content/comment_retry.json`. The next run retries those first (`comment_links.build()` does it), and drops an entry once its comment is posted.
- Manual check: `python3 comment_links.py --title "best collagen supplements"` prints the comment that would be posted; exit code 3 means it would go to retry. `--retry` re-tries the queue, `--backfill` posts on `VIDEO_IDS`.
