"""思考内容过滤：剥离模型输出里的 thinking 段。

不同厂商的思考标记不统一：GLM / DeepSeek 常见 `...`，
部分网关用 `<|thinking|>...</thinking>`。这里统一处理：
- 流式：ThinkingFilter 逐块过滤，跨块的标记也能识别
- 整段：strip_thinking

只有出现标记时才裁剪，普通回答原样返回。
"""

from __future__ import annotations

_LT = "<"
_GT = ">"
_SLASH = "/"
_OPEN_TAG = _LT + "think" + _GT
_CLOSE_TAG = _LT + _SLASH + "think" + _GT
_OPEN_LONG_TAG = _LT + "thinking" + _GT
_CLOSE_LONG_TAG = _LT + _SLASH + "thinking" + _GT
_OPEN_PIPE_TAG = _LT + "|thinking|" + _GT
_CLOSE_PIPE_TAG = _LT + "|" + _SLASH + "thinking|" + _GT

OPEN_MARKERS = (_OPEN_TAG, _OPEN_LONG_TAG, _OPEN_PIPE_TAG)
CLOSE_MARKERS = (_CLOSE_TAG, _CLOSE_LONG_TAG, _CLOSE_PIPE_TAG)

# 思考段迟迟不闭合时最多缓存这么多字符，避免异常输出撑大内存
_MAX_BUFFER = 20000


def _find_earliest(text: str, markers: tuple[str, ...]) -> tuple[int, str]:
    best = -1
    best_marker = ""
    for marker in markers:
        pos = text.find(marker)
        if pos >= 0 and (best < 0 or pos < best):
            best, best_marker = pos, marker
    return best, best_marker


def _partial_suffix(text: str, markers: tuple[str, ...]) -> int:
    """返回需要挂起的尾部长度：尾部是某个标记的前缀时不能提前输出。"""
    limit = min(len(text), max(len(marker) for marker in markers) - 1)
    for size in range(limit, 0, -1):
        tail = text[-size:]
        if any(marker.startswith(tail) for marker in markers):
            return size
    return 0


class ThinkingFilter:
    """增量过滤器：feed 返回可安全输出的文本，flush 收尾。"""

    def __init__(self) -> None:
        self._buf = ""
        self._thinking = False

    def feed(self, delta: str) -> str:
        if not delta:
            return ""
        self._buf += delta
        return self._drain(final=False)

    def flush(self) -> str:
        return self._drain(final=True)

    def _drain(self, final: bool) -> str:
        out: list[str] = []
        while True:
            if self._thinking:
                pos, marker = _find_earliest(self._buf, CLOSE_MARKERS)
                if pos < 0:
                    # 思考还没结束：非收尾保留缓冲，收尾时整段丢弃
                    if final:
                        self._buf = ""
                    elif len(self._buf) > _MAX_BUFFER:
                        self._buf = self._buf[-_MAX_BUFFER:]
                    return "".join(out)
                self._buf = self._buf[pos + len(marker):]
                self._thinking = False
                continue

            open_pos, open_marker = _find_earliest(self._buf, OPEN_MARKERS)
            close_pos, close_marker = _find_earliest(self._buf, CLOSE_MARKERS)

            if close_pos >= 0 and (open_pos < 0 or close_pos < open_pos):
                # 没有开标签却出现闭标签：它之前的整段都是思考草稿
                self._buf = self._buf[close_pos + len(close_marker):]
                continue

            if open_pos >= 0:
                out.append(self._buf[:open_pos])
                self._buf = self._buf[open_pos + len(open_marker):]
                self._thinking = True
                continue

            if final:
                out.append(self._buf)
                self._buf = ""
                return "".join(out)

            # 尾部可能是标记的前半段，先扣住；其余可以安全输出
            hold = _partial_suffix(self._buf, OPEN_MARKERS + CLOSE_MARKERS)
            if hold:
                out.append(self._buf[:-hold])
                self._buf = self._buf[-hold:]
            else:
                out.append(self._buf)
                self._buf = ""
            return "".join(out)


def strip_thinking(text: str) -> str:
    """整段文本清洗：去掉思考段，保留正式回答。"""
    flt = ThinkingFilter()
    return flt.feed(text) + flt.flush()
