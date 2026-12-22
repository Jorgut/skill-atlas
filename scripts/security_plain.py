#!/usr/bin/env python3
"""Plain-language security verdict card for one skill directory.

This is an explanation layer for people who do not read code. It does not create
a new verdict: it reuses the static findings and explains the decision in everyday
language. Like the review itself, it is a reading aid, not proof of safety.
"""

from __future__ import annotations

from pathlib import Path

import security_review_skills as review

MAX_PLAIN_ACTIONS = 6
MAX_DETAILS = 20

_MESSAGES = {
    "en": {
        "secret-path": "It can access usual places where passwords or keys are kept (for example ~/.ssh or ~/.aws).",
        "env-secret": "It mentions passwords, API keys or tokens from environment variables.",
        "destructive-rm": "It includes a command that can delete files or whole folders.",
        "sudo": "It asks for admin-level permission (sudo).",
        "curl-pipe-shell": "It downloads something from the internet and runs it immediately.",
        "remote-exec": "It runs code created at runtime (eval or similar).",
        "base64-exec": "It decodes hidden content, which may then be run.",
        "profile-persistence": "It can change your shell startup files, so it keeps affecting new terminals.",
        "agent-config": "It can change your AI-agent settings.",
        "broad-home-write": "It may move or change many files in your home folder or their permissions.",
        "prompt-injection": "Its text has instructions that try to steer the AI in ways you did not ask for.",
        "auto-install": "It can install extra software.",
        "credential-upload": "It may send passwords, tokens or keys somewhere.",
        "action-required": "It contains an install-time directive that demands an action.",
        "install-time-instruction": "It asks for something to run automatically when the skill is installed.",
        "encoded-blob": "It contains encoded data that could hide code.",
        "compressed-payload": "It contains compressed data that could hide code.",
        "dynamic-context-exec": "It can run code it creates at run time.",
        "new-function-exec": "It builds a function from text while running, which can hide code.",
        "static-host": "It mentions a free static web host often used for temporary payloads.",
        "relay-host": "It mentions a relay or callback host, used by some malicious tools.",
        "credential-store-target": "It looks at browser or crypto-wallet sign-in data.",
        "screen-or-clipboard-access": "It can read your screen or clipboard.",
        "system-tamper": "It can change system security settings or hosts files.",
        "download-executable": "It can download an executable file.",
        "self-overwrite": "It can change its own files.",
        "silent-error-swallow": "It hides errors without telling you.",
        "unknown-network": "It points to an outside website or network address.",
        "remote-resource": "It loads a script or other resource from the internet.",
        "bundled-dependencies": "It bundles third-party code that should be reviewed too.",
        "hidden-payload-chain": "It combines hidden encoded content with code execution.",
    },
    "zh": {
        "secret-path": "它可能读取常见的密码或密钥位置（例如 ~/.ssh 或 ~/.aws）。",
        "env-secret": "它提到了环境变量里的密码、API key 或 token。",
        "destructive-rm": "它包含一条可能会删除文件或整个目录的命令。",
        "sudo": "它会要求管理员权限（sudo）。",
        "curl-pipe-shell": "它会从网上下载一段内容并立刻运行。",
        "remote-exec": "它会在运行时执行动态生成的代码（如 eval）。",
        "base64-exec": "它会解码隐藏内容，解码后的内容可能还会被执行。",
        "profile-persistence": "它会修改 shell 启动文件，因此以后打开终端也会受影响。",
        "agent-config": "它会修改你的 AI Agent 设置。",
        "broad-home-write": "它可能会移动或修改你主目录里的大批文件，或修改它们的权限。",
        "prompt-injection": "它的文字里有一些指令，试图让 AI 做你没有要求的事。",
        "auto-install": "它会安装额外的软件包。",
        "credential-upload": "它可能把密码、token 或密钥发送出去。",
        "action-required": "它包含一条要求立刻执行的安装指令。",
        "install-time-instruction": "它要求在安装时自动运行某些东西。",
        "encoded-blob": "它包含一段编码数据，可能藏着代码。",
        "compressed-payload": "它包含压缩数据，可能藏着代码。",
        "dynamic-context-exec": "它会用 Node 的 vm 机制运行代码。",
        "new-function-exec": "它会在运行时把一段文字变成函数并执行，可能藏有代码。",
        "static-host": "它提到了一个常被用来放置临时恶意内容的免费静态网站托管服务。",
        "relay-host": "它提到了中转或回调用的主机，一些恶意工具会用到。",
        "credential-store-target": "它会查看浏览器或加密钱包里保存的登录数据。",
        "screen-or-clipboard-access": "它会读取你的屏幕或剪贴板。",
        "system-tamper": "它可能会修改系统的安全设置或 hosts 文件。",
        "download-executable": "它能下载可执行文件。",
        "self-overwrite": "它能修改自己的文件。",
        "silent-error-swallow": "它会静默吞掉错误，不告诉你发生了什么。",
        "unknown-network": "它指向外部网站或网络地址。",
        "remote-resource": "它会从互联网加载脚本或其他资源。",
        "bundled-dependencies": "它捆绑了第三方代码，那些代码也应一起检查。",
        "hidden-payload-chain": "它把编码/隐藏内容和执行代码组合在一起。",
    },
}

_FALLBACK = {
    "en": "It has a code pattern that needs an expert to look at it.",
    "zh": "它有一个需要懂技术的人看一下的代码模式。",
}

_DECISIONS = {
    "en": {
        "unsafe": {
            "decision": "do-not-install",
            "headline": "Do not install this skill — ask someone you trust to look at it first.",
            "what_you_can_do": [
                "Do not install it for now.",
                "If it is already installed, stop using it and ask someone you trust to check or remove it.",
                "Show the detailed report to someone who understands code, or to your AI assistant.",
            ],
        },
        "review-needed": {
            "decision": "ask-someone",
            "headline": "This needs a person to look at it — do not install it yet.",
            "what_you_can_do": [
                "Do not install it until someone you trust has looked at it.",
                "If it is already installed, do not update it for now.",
                "Show the detailed report to someone who understands code, or to your AI assistant.",
            ],
        },
        "safe": {
            "decision": "no-obvious-problem",
            "headline": "No obvious problem found — this is not a guarantee that the skill is safe.",
            "what_you_can_do": [
                "No action needed — but only use skills from people or sites you trust.",
                "If it asks for passwords, keys or admin permission, stop and ask someone you trust.",
            ],
        },
    },
    "zh": {
        "unsafe": {
            "decision": "do-not-install",
            "headline": "先不要安装这个技能 —— 先让懂的人看一下。",
            "what_you_can_do": [
                "先不要安装。",
                "如果已经安装了，先停用它，并找信任的人帮你检查或删除。",
                "把详细报告给对方看：一个懂代码的人，或者你的 AI 助手。",
            ],
        },
        "review-needed": {
            "decision": "ask-someone",
            "headline": "这里需要有人再看一看 —— 先不要安装。",
            "what_you_can_do": [
                "在信任的人看过之前，先不要安装。",
                "如果已经安装了，先不要更新。",
                "把详细报告给对方看：一个懂代码的人，或者你的 AI 助手。",
            ],
        },
        "safe": {
            "decision": "no-obvious-problem",
            "headline": "没有发现明显问题 —— 但这不代表它一定安全。",
            "what_you_can_do": [
                "不需要做什么 —— 但只使用你信任的人或网站提供的技能。",
                "如果它要你输入密码、密钥或给管理员权限，停下来，找信任的人问一问。",
            ],
        },
    },
}

_LIMITS = {
    "en": (
        "This is an automatic check of the skill's files. It cannot prove that a "
        "skill is safe or dangerous, and it cannot tell whether the author is "
        "trustworthy. \"No obvious problem\" only means these checks found nothing."
    ),
    "zh": (
        "这是对技能文件的自动检查。它不能证明这个技能安全或危险，也无法判断作者是否可信。"
        "\"没有发现明显问题\" 只表示这些检查没有发现什么。"
    ),
}

_HEADINGS = {
    "en": {"title": "Skill check", "may": "What it may do", "you": "What you can do",
           "limits": "Important", "details": "Technical details"},
    "zh": {"title": "技能安全检查", "may": "它可能做什么", "you": "你可以怎么做",
           "limits": "说明", "details": "技术细节"},
}

_SEVERITY_ORDER = {"unsafe": 0, "review-needed": 1, "safe": 2}


def _language(lang: str) -> str:
    if lang not in _MESSAGES:
        raise ValueError(f"unsupported language: {lang}")
    return lang


def explain(path: str | Path, lang: str = "en") -> dict:
    """Return the plain-language verdict card and its technical backing data."""
    lang = _language(lang)
    root = Path(path).expanduser()
    if not root.exists():
        raise ValueError(f"skill path does not exist: {root}")
    findings = review.review_target(root)
    verdict = review.verdict(findings)
    decision = _DECISIONS[lang][verdict]

    ordered = sorted(findings, key=lambda finding: _SEVERITY_ORDER.get(finding.severity, 3))
    messages: list[str] = []
    seen_rules: set[str] = set()
    for finding in ordered:
        if finding.rule_id in seen_rules:
            continue
        seen_rules.add(finding.rule_id)
        messages.append(_MESSAGES[lang].get(finding.rule_id, _FALLBACK[lang]))
    ignored = max(0, len(messages) - MAX_PLAIN_ACTIONS)
    messages = messages[:MAX_PLAIN_ACTIONS]

    details = [
        {
            "rule_id": finding.rule_id,
            "severity": finding.severity,
            "file": finding.file,
            "line": finding.line,
            "excerpt": finding.excerpt,
            "context": finding.context,
        }
        for finding in ordered
    ]
    return {
        "schema_version": 1,
        "path": str(root.resolve()),
        "name": root.name,
        "language": lang,
        "verdict": verdict,
        "decision": decision["decision"],
        "headline": decision["headline"],
        "what_it_may_do": messages,
        "more_plain_warnings": ignored,
        "what_you_can_do": decision["what_you_can_do"],
        "limits": _LIMITS[lang],
        "details": details,
    }


def render_markdown(card: dict, details: bool = False) -> str:
    """Render the card for a person who does not read code."""
    lang = card["language"]
    headings = _HEADINGS[lang]
    lines = [f"# {headings['title']}: {card['name']}", "", f"**{card['headline']}**", ""]
    lines += [f"## {headings['may']}", ""]
    if card["what_it_may_do"]:
        lines += [f"- {message}" for message in card["what_it_may_do"]]
        if card["more_plain_warnings"]:
            extra = card["more_plain_warnings"]
            if lang == "zh":
                lines.append(f"- 另外还有 {extra} 类提示，在技术细节里可以看到。")
            else:
                lines.append(f"- {extra} more kind(s) of warning are shown in the technical details.")
    else:
        lines.append("- The automatic checks found no specific warning." if lang == "en"
                     else "- 自动检查没有发现具体的警示。")
    lines += ["", f"## {headings['you']}", ""]
    lines += [f"- {item}" for item in card["what_you_can_do"]]
    lines += ["", f"## {headings['limits']}", "", card["limits"]]
    if details:
        lines += ["", f"## {headings['details']}", "",
                  f"- verdict: {card['verdict']}",
                  f"- findings: {len(card['details'])}"]
        for finding in card["details"][:MAX_DETAILS]:
            lines.append(f"- `{finding['rule_id']}` {finding['file']}:{finding['line']} — {finding['excerpt']}")
        if len(card["details"]) > MAX_DETAILS:
            lines.append(f"- ... {len(card['details']) - MAX_DETAILS} more in the JSON output")
    return "\n".join(lines)
