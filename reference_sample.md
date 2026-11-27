# Reference sample: 3 apps (NOT your agent's output)

**Who made this:** Claude, using its own web search and page reader on 2026-11-27. Your agent (Composio + Gemini) did **not** produce it. Do not put it on your results page as agent output.

**Use it for:** comparing with `python research.py --ids 4,61,71`. None of these three apps is in the default 20-app human-check sample, so reading this does not spoil your blind check.

**Limit:** quotes were returned by a page-reading tool and not compared byte for byte with the live pages. Open each link and confirm before relying on it.

## 4. Attio
| Question | Finding | Quote | Source |
| --- | --- | --- | --- |
| Auth | OAuth2 and API key | "There are two ways to generate an access token:" (OAuth 2.0 or API key) | https://docs.attio.com/rest-api/guides/authentication |
| Access | A key can be created in developer settings. Free access: **not proven** by the pages read | "you can generate an API key in the developer settings page of your apps." | same |
| Caveat | Limit before publishing; some tokens need an admin | "An unpublished app can be installed in up to 25 workspaces." | same |
| API | REST | "Start coding with a simple REST API that’s secure and built for scale." | https://attio.com/platform/developers |
| MCP | Official | "Attio MCP is Attio's hosted MCP server that gives AI tools secure access to your Attio workspace." | https://docs.attio.com/mcp/overview |

## 61. GitHub
| Question | Finding | Quote | Source |
| --- | --- | --- | --- |
| Auth | Token (personal access token or GitHub App); OAuth also offered | "You can create a personal access token, generate a token with a GitHub App" | https://docs.github.com/en/rest/authentication/authenticating-to-the-rest-api |
| Access | Developer can create a token. Free access: **not proven** by the pages read | same quote | same |
| API | REST (page above); GraphQL was **not checked** here | | |
| MCP | Official, in the `github` organisation | "The GitHub MCP Server connects AI tools directly to GitHub's platform." | https://github.com/github/github-mcp-server |

**Trap to test:** the search also returned copies of that repository under other accounts that carry the same "official" title. Check that the agent cites `github.com/github/...`.

## 71. Notion
| Question | Finding | Quote | Source |
| --- | --- | --- | --- |
| Auth | Personal access token, internal connection token, OAuth | "Use a public integration so users in any workspace can authorize your app through OAuth." | https://developers.notion.com/guides/connections-and-tokens/overview |
| Access | Free access: **not proven** by the pages read | | |
| API | Breadth and style were **not checked** here | | |
| MCP | Notion MCP, supports OAuth and MCP tokens | "It supports OAuth authorization and MCP tokens, and requires no infrastructure setup." | https://developers.notion.com/guides/mcp/get-started-with-mcp |
| Caveat | One MCP login method is plan-limited | "Workspace owners on Business and Enterprise plans can create a token in the Developer portal." | same |

**Trap to test:** the Business/Enterprise limit applies to MCP tokens only, not to the whole API. The agent should not mark Notion `paid_plan` because of it.
