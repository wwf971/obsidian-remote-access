# what an op of the agent refuses with: a code, words, and data saying why
# (data.reason). op_run of agent_loop.py turns it into { code, message, data }.

from remote_protocol import CODE_FAILURE, CODE_NOT_FOUND, CODE_NOT_READY, CODE_REFUSED  # noqa: F401  re-exported

CODE_BAD = CODE_FAILURE


class AgentError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = int(code)
        self.message = message
        self.data = data


def answer_ok(data=None):
    return {"code": 0, "message": "", "data": data if data is not None else {}}


def answer_error(code, message, data=None):
    answer = {"code": int(code), "message": message}
    if data is not None:
        answer["data"] = data
    return answer
