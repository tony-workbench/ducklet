"""Every limit that more than one part of Ducklet keeps to. The page holds its share in `ui/limits.js`; a test
compares the two. What is longer than a limit is refused in words, never cut silently."""

from __future__ import annotations

# --- what the learner may send, in characters ----------------------------------------------------------------
MAX_MESSAGE = 4000  # one message to the friend
MAX_HELP_MESSAGE = 500  # words sent along with the program while writing
MAX_PLAN = 3000
MAX_CODE = 20_000
MAX_ANSWER_TEXT = 200  # an answer worked out by hand, a guess about a probe
MAX_WORKING = 500  # how it was worked out; a prediction while tracing
MAX_TITLE = 80
MAX_PROBLEM = 4000
MAX_LESSON = 60_000  # lesson text given to the model
MAX_REQUEST_ID = 64
MAX_SPOKEN_LINE = 600  # a line of the friend that is read out

# --- what the server reads, in bytes --------------------------------------------------------------------------
MAX_BODY = 256 * 1024  # a JSON request: a program of MAX_CODE characters fits, whatever its alphabet
MAX_AUDIO = 8 * 1024 * 1024  # one recording
MAX_MODEL_ANSWER = 8 * 1024 * 1024  # a service's answer (speech comes back as base64)

# --- time ------------------------------------------------------------------------------------------------------
SHORTEST_PAUSE_MS = 300  # the page reports no shorter silence
ANSWER_SECONDS = 30.0  # one request of the learner, all model calls and waits in it
LONG_SECONDS = 180.0  # preparing a problem, or a model on this computer
ATTEMPTS = 3  # for one piece of text: drafts, unreadable answers and dropped connections together
