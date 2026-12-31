"""Pre-flight gate: never publish a video whose comment has no source.

Owner rule (2026-12-20, restated 2026-12-31): every video carries one comment, and
that comment is only ever the matching article of ours - never a guessed link and
never a disclosure-only comment. make_video.py uploads the video before it builds
the comment, so without this gate a topic with no matching article would go out
comment-less. This module answers one question before the upload: which pending
topic, if any, can be published with its comment today.
"""


def pick_topic(pending, build_comment, log=print):
    """First pending topic whose comment builds, or None.

    pending is the queue in order; build_comment is comment_links.build_comment
    (title, topic_id, links=...) -> {"ok", "reason", ...}. Deterministic: it makes
    no upload, no comment and no state change, so it is safe to run first.
    """
    if not pending:
        return None
    first = pending[0]
    for t in pending:
        res = build_comment(t.get("title", ""), t.get("id"), links=bool(t.get("links")))
        if res.get("ok"):
            if t is not first:
                log("pre-flight: topic %s has no matching article; publishing topic %s instead (%s)"
                    % (first.get("id"), t.get("id"), t.get("title")))
            return t
        log("pre-flight: skip topic %s (%s): %s"
            % (t.get("id"), t.get("title"), str(res.get("reason", ""))[:160]))
    return None
