# Security explain — a plain-language verdict card

`security explain` is for people who do not read code. It turns the static
review of one skill directory into everyday language and a default action. It
does **not** create a new verdict, execute the skill, fetch the internet, or
judge whether the author is trustworthy.

```bash
python3 scripts/skill_atlas.py security explain --path /path/to/skill
python3 scripts/skill_atlas.py security explain --path /path/to/skill --lang zh
python3 scripts/skill_atlas.py security explain --path /path/to/skill --details
python3 scripts/skill_atlas.py security explain --path /path/to/skill --format json
```

The card has one of three decisions:

| Verdict | `decision` | Headline |
| --- | --- | --- |
| `unsafe` | `do-not-install` | Do not install this skill — ask someone you trust to look at it first. |
| `review-needed` | `ask-someone` | This needs a person to look at it — do not install it yet. |
| `safe` | `no-obvious-problem` | No obvious problem found — this is not a guarantee that the skill is safe. |

For example (Chinese output):

```text
# 技能安全检查: youtube-clipper

**先不要安装这个技能 —— 先让懂的人看一下。**

## 它可能做什么

- 它包含一条可能会删除文件或整个目录的命令。
- 它会安装额外的软件包。
- 它会要求管理员权限（sudo）。
- 它指向外部网站或网络地址。

## 你可以怎么做

- 先不要安装。
- 如果已经安装了，先停用它，并找信任的人帮你检查或删除。
- 把详细报告给对方看：一个懂代码的人，或者你的 AI 助手。
```

## What is in the JSON output

- `verdict`, `decision`, `headline`
- `what_it_may_do`: one plain-language sentence per distinct rule (capped at 6;
  `more_plain_warnings` counts the rest)
- `what_you_can_do`: plain next steps
- `limits`: the "not proof" boundary
- `details`: rule id, file, line, excerpt and context for the technical reader

`--details` exposes the technical fields in the Markdown text. They are always
included in JSON so an Agent or helper can read them without re-running the
scan. `--lang` currently accepts `en` and `zh`; `--format` accepts
`markdown` (default) and `json`.

## What it is not

A `safe` result means only that the current static rules matched nothing. The
card cannot see whether the author is trustworthy, cannot run the skill, and is
not a guarantee of safety. Ordinary users should show a `review-needed` or
`unsafe` card to a person they trust, or to their AI assistant, rather than try
to read the technical details themselves.
