# Skill audit

The installed `openai-docs` and `skill-creator` guides were read. Codex documents repository skills under `.agents/skills`, inherited AGENTS instructions, and restarting when a skill update is unresolved. This session restricts writes to `.agents`. The hand-authored guides live under `docs/skills` for direct reading. Their automatic activation has not been verified. [Codex skills](https://developers.openai.com/codex/skills) · [AGENTS.md](https://developers.openai.com/codex/guides/agents-md)

| Candidate | Intended scope | Decision |
| --- | --- | --- |
| [Superpowers](https://github.com/obra/superpowers) | Planning, debugging, verification | Deferred. Its workflow and executable setup would need review against the existing agent instructions. |
| [OpenAI skills](https://github.com/openai/skills) | Test and development aids | Deferred. Built-in guidance covers the initial skill work. |
| [Vercel agent skills](https://github.com/vercel-labs/agent-skills) | React and web accessibility | Deferred to frontend implementation review. |
| [Impeccable](https://github.com/pbakaus/impeccable) | UI critique | Deferred to browser review. |
| [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | Design research | Deferred. No initial workflow dependency. |
| [Anthropic skills](https://github.com/anthropics/skills) | Frontend and web testing | Deferred. Review per-skill licensing and shell requirements before applying. |

GitHub displayed approximately 336.5k stars for Superpowers (MIT), 29.5k for OpenAI Skills (per-directory licensing), 35.8k for Vercel Agent Skills, 125.6k for Impeccable (Apache-2.0), 162.7k for UI UX Pro Max (MIT), and 207.2k for Anthropic Skills at inspection. These are repository-level observations. Remote commit IDs, activity, scripts, tools, and the licenses of unselected individual skills remain unverified. No remote package was installed or executed.
