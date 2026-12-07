// Generates the Claude Code project structure files for the exported agent zip package.
import type { AgentSource } from './package.ts'

interface ArchSummary {
  name: string
  title: string
  design_version: number
  requirements: Record<string, unknown>
  components: {
    id: string
    name: string
    type: string
    layer: string
    technology: string
    catalog_slug: string
    replicas: number
    owns_tables: string[]
    stores_tables: string[]
    serves: string[]
  }[]
}

const one = (s: string) => s.replace(/\s+/g, ' ').trim()
const json = (v: unknown) => `${JSON.stringify(v, null, 2)}\n`

function stackSummary(arch: ArchSummary): string {
  const byType = (types: string[]) =>
    arch.components.filter(c => types.includes(c.type)).map(c => `${one(c.name)} (${one(c.technology)})`)
  const rows = [
    ['Services / Workers', byType(['vm', 'asset', 'worker'])],
    ['Data stores', byType(['database', 'cache', 'bucket', 'warehouse'])],
    ['Messaging / Async', byType(['queue'])],
    ['Edge / Gateway', byType(['gateway', 'cdn'])],
    ['Clients', byType(['client'])],
  ].filter(([, items]) => (items as string[]).length > 0)
  return rows.map(([k, items]) => `- **${k}**: ${(items as string[]).join(', ')}`).join('\n') || '- See `spec/architecture.json`.'
}

export function claudeMd(s: AgentSource, arch: ArchSummary, taskCount: number): string {
  const reqs = arch.requirements ?? {}
  const regions = Number(reqs.regions ?? 1)
  return `# ${one(s.name)}

@AGENTS.md

## Project overview
- **Title**: ${one(s.title)} (design v${s.version})
- **Target scale**: ${reqs.expected_users ?? 'unspecified'} users, ${reqs.expected_qps ?? 'unspecified'} QPS, ${reqs.availability_target ?? 'unspecified'}% SLA, ${regions} region(s)
- **Build plan**: ${taskCount} ordered tasks in \`plan/BUILD_PLAN.md\` and \`plan/tasks.json\` (track progress in \`plan/PROGRESS.md\`)

## Tech stack
${stackSummary(arch)}

## Commands
- **Start local stack**: \`docker compose up -d\` (after creating \`infra/docker-compose.yml\` in T01)
- **Run tests & checks**: run the single verification command documented in T01 before marking any task done
- **Build project**: \`/build-project\` (executes \`plan/BUILD_PLAN.md\` task by task)
- **Deploy checklist**: \`/deploy\` (reads \`.claude/skills/deploy/deploy-config.md\`; requires human confirmation)

## Coding conventions & modular rules
- Topic-specific rules live in \`.claude/rules/\` (\`code-style.md\`, \`testing.md\`, \`api-conventions.md\`) and auto-load for matching file paths.
- Keep component IDs, API paths, event names, and table names identical to \`spec/architecture.json\`, \`spec/openapi.json\`, \`spec/asyncapi.json\`, and \`spec/data-model.json\`.
- Services write only tables they own; cross-service reads use APIs or deduplicated events via transactional outbox.
- Personal overrides belong in \`CLAUDE.local.md\` and \`.claude/settings.local.json\` (gitignored).
`
}

export function claudeLocalMd(s: AgentSource): string {
  return `# Local overrides for ${one(s.name)} (do not commit)

Add machine-specific environment notes, local port mappings, preferred test subsets, or personal workflow overrides here. This file is listed in \`.gitignore\`.
`
}

export function mcpJson(arch: ArchSummary): string {
  const slugs = new Set(arch.components.map(c => c.catalog_slug.toLowerCase()))
  const servers: Record<string, unknown> = {
    github: {
      command: 'npx',
      args: ['-y', '@modelcontextprotocol/server-github'],
      env: { GITHUB_PERSONAL_ACCESS_TOKEN: '${GITHUB_TOKEN}' },
    },
    filesystem: {
      command: 'npx',
      args: ['-y', '@modelcontextprotocol/server-filesystem', '.'],
    },
  }
  if (slugs.has('postgresql') || arch.components.some(c => /postgres/i.test(c.technology))) {
    servers.postgres = {
      command: 'npx',
      args: ['-y', '@modelcontextprotocol/server-postgres', '${DATABASE_URL}'],
    }
  }
  if (slugs.has('redis-cache') || arch.components.some(c => /redis/i.test(c.technology))) {
    servers.redis = {
      command: 'npx',
      args: ['-y', '@modelcontextprotocol/server-redis', '${REDIS_URL}'],
    }
  }
  return json({ mcpServers: servers })
}

export function gitignoreFile(): string {
  return `# Claude Code local overrides and isolated worktrees
CLAUDE.local.md
.claude/settings.local.json
.claude/worktrees/
worktrees/

# Environment & secrets
.env
.env.local
.env.*.local

# Dependencies & build outputs
node_modules/
.venv/
__pycache__/
*.pyc
dist/
build/
.pytest_cache/
`
}

export function claudeSettingsJson(): string {
  return json({
    permissions: {
      allow: [
        'Read',
        'Edit',
        'Write',
        'Glob',
        'Grep',
        'Bash(git status*)',
        'Bash(git diff*)',
        'Bash(docker compose*)',
        'Bash(pytest*)',
        'Bash(npm test*)',
        'Bash(npm run*)',
      ],
      deny: [
        'Bash(rm -rf /*)',
        'Bash(git push --force*)',
        'Bash(git reset --hard*)',
        'Read(.env)',
      ],
    },
    hooks: {
      PreToolUse: [
        {
          matcher: 'Bash',
          hooks: [
            {
              type: 'command',
              command: 'bash .claude/hooks/validate-bash.sh',
            },
          ],
        },
      ],
    },
    env: {
      CLAUDE_CODE_ENABLE_TELEMETRY: '0',
    },
  })
}

export function claudeSettingsLocalJson(): string {
  return json({
    permissions: {
      allow: [],
      deny: [],
    },
    env: {},
  })
}

function rulesFiles(arch: ArchSummary): Record<string, string> {
  const hasSql = arch.components.some(c => /postgres|mysql|cockroach/i.test(`${c.catalog_slug} ${c.technology}`))
  return {
    '.claude/rules/code-style.md': `---
paths:
  - "services/**"
  - "src/**"
  - "packages/**"
---

# Code Style Rules

- Keep functions focused and small with shallow nesting and early returns.
- Do not duplicate logic across service modules; extract shared helpers for error handling, trace propagation, and outbox publishing.
- Never hardcode secrets, credentials, or environment-specific URLs; load configuration from typed environment variables documented in \`.env.example\`.
- Enforce strict static typing and formatting/linting checks defined in T01 before completing any task.
- Preserve existing service ownership boundaries: a service writes only its own tables${hasSql ? ' (enforced by per-service DB roles)' : ''}.
`,
    '.claude/rules/testing.md': `---
paths:
  - "tests/**"
  - "**/*.test.*"
  - "**/*_test.*"
  - "**/test_*.py"
---

# Testing Rules

- Every task in \`plan/BUILD_PLAN.md\` is complete only when all items in its "Done when" checklist have passing automated tests.
- Cover unit rules (including rejected/invalid input), HTTP/OpenAPI contract checks, event schema validation, and idempotent consumer deduplication on \`event_id\`.
- Use local fakes or testcontainers for external third-party APIs; never call paid or production services from tests.
- Never relax assertions or report a test as passing unless you observed it pass after your final edit.
`,
    '.claude/rules/api-conventions.md': `---
paths:
  - "spec/**"
  - "services/**"
  - "**/routes/**"
  - "**/api/**"
---

# API & Event Conventions

- Keep HTTP paths, methods, request/response field names, and status codes aligned with \`spec/openapi.json\`.
- Return errors using \`application/problem+json\` with \`type\`, \`title\`, \`status\`, \`detail\`, and \`trace_id\`.
- Mutating endpoints that may be retried must accept and enforce an \`Idempotency-Key\` header.
- Collection endpoints must use cursor pagination (\`limit\`, \`next_cursor\`).
- Propagate \`trace_id\` on every HTTP request and async event; validate events against \`spec/events/*.schema.json\` and \`spec/asyncapi.json\`.
`,
  }
}

function skillsFiles(s: AgentSource, arch: ArchSummary): Record<string, string> {
  const stores = arch.components.filter(c => ['database', 'cache', 'bucket', 'warehouse', 'queue'].includes(c.type))
  const services = arch.components.filter(c => ['vm', 'asset', 'worker', 'gateway', 'cdn'].includes(c.type))
  const regions = Number(arch.requirements?.regions ?? 1)
  return {
    '.claude/skills/build-project/SKILL.md': `---
name: build-project
description: Build this project from its architecture specification task by task using AGENTS.md and plan/BUILD_PLAN.md.
---

Read \`@AGENTS.md\`, \`@plan/BUILD_PLAN.md\`, and \`@plan/PROGRESS.md\`.
Continue from the first incomplete task in \`plan/tasks.json\` (respecting \`depends_on\`).
For each task:
1. Read every file listed in its \`read\` field.
2. Implement the deliverables and write the tests in \`done_when\`.
3. Run the verification suite and record the exact commands and outcome in \`plan/PROGRESS.md\`.
4. Stop after each phase and summarize what works, what was tested, and what needs human review.
`,
    '.claude/skills/deploy/SKILL.md': `---
name: deploy
description: Prepare and validate deployment configuration for this architecture. Always ask a human before applying infrastructure changes.
---

Read \`.claude/skills/deploy/deploy-config.md\` and \`spec/architecture.json\`.
1. Verify all tasks in \`plan/PROGRESS.md\` pass locally and no secrets are committed.
2. Generate or validate Infrastructure-as-Code and container manifests matching \`deploy-config.md\`.
3. Run dry-run / plan checks only.
4. **STOP and ask the human for explicit approval** before provisioning cloud resources, applying Terraform/Helm changes, or deploying to production.
`,
    '.claude/skills/deploy/deploy-config.md': `# Deployment Configuration: ${one(s.name)}

- **Target regions**: ${regions} region(s)
- **Availability target**: ${arch.requirements?.availability_target ?? '99.9'}%
- **Services & edge tiers**: ${services.map(c => `${one(c.name)} (${one(c.technology)}, x${c.replicas})`).join('; ') || 'see spec/architecture.json'}
- **Stateful stores & brokers**: ${stores.map(c => `${one(c.name)} (${one(c.technology)}, x${c.replicas})`).join('; ') || 'see spec/architecture.json'}

## Pre-deploy checklist
- [ ] All unit, contract, and end-to-end flow tests in \`plan/BUILD_PLAN.md\` pass.
- [ ] Least-privilege database roles and backup/restore scripts verified locally.
- [ ] TLS termination, rate limits, health checks, and observability exporters configured.
- [ ] Explicit human approval obtained before any cloud mutation.
`,
  }
}

function agentsFiles(): Record<string, string> {
  return {
    '.claude/agents/architecture-reviewer.md': `---
name: architecture-reviewer
description: Checks finished work against the architecture specification. Use after each build task.
tools: Read, Grep, Glob
---

Compare the code for the task you are given with \`spec/architecture.json\`, \`spec/connections.md\`, and the contract files (\`spec/openapi.json\`, \`spec/asyncapi.json\`, \`spec/data-model.json\`). Report each mismatch with the file and the specification it breaks: wrong table ownership, missing or extra fields, undeclared connections, missing deduplication or outbox, missing authentication, untested "Done when" items. Do not change files.
`,
    '.claude/agents/code-reviewer.md': `---
name: code-reviewer
description: Reviews code changes for modularity, typing, error handling, test coverage, and adherence to .claude/rules/.
tools: Read, Grep, Glob
---

Review recent implementation changes against \`.claude/rules/code-style.md\`, \`.claude/rules/testing.md\`, and \`.claude/rules/api-conventions.md\`. Flag duplicated logic, missing error handling or \`application/problem+json\` responses, missing \`trace_id\` propagation, weak tests, or unverified claims. Report concrete file and line references without editing files.
`,
    '.claude/agents/security-auditor.md': `---
name: security-auditor
description: Audits authentication, authorization, least-privilege DB roles, secrets hygiene, rate limiting, and input validation.
tools: Read, Grep, Glob
---

Audit the codebase for security issues: hardcoded secrets or tokens, missing JWT/service-identity checks on protected routes, cross-service database write access, missing \`Idempotency-Key\` or rate limiting at the gateway, unvalidated event payloads, or unsafe shell/SQL construction. Report findings by severity with remediation steps.
`,
  }
}

function validateBashHook(): string {
  return `#!/usr/bin/env bash
# PreToolUse hook for Bash: blocks destructive commands before execution.
set -euo pipefail

INPUT="$(cat || true)"
if echo "$INPUT" | grep -Eqi 'rm[[:space:]]+-rf[[:space:]]+/($|[[:space:]])|git[[:space:]]+push[[:space:]]+.*--force|git[[:space:]]+reset[[:space:]]+--hard|DROP[[:space:]]+DATABASE|mkfs\\.|dd[[:space:]]+if='; then
  echo "Blocked unsafe command by .claude/hooks/validate-bash.sh. Ask a human before running destructive operations." >&2
  exit 2
fi
exit 0
`
}

export function claudePackageFiles(s: AgentSource, arch: ArchSummary, taskCount: number): Record<string, string> {
  return {
    'CLAUDE.md': claudeMd(s, arch, taskCount),
    'CLAUDE.local.md': claudeLocalMd(s),
    '.mcp.json': mcpJson(arch),
    '.gitignore': gitignoreFile(),
    '.claude/settings.json': claudeSettingsJson(),
    '.claude/settings.local.json': claudeSettingsLocalJson(),
    ...rulesFiles(arch),
    ...skillsFiles(s, arch),
    ...agentsFiles(),
    '.claude/hooks/validate-bash.sh': validateBashHook(),
    // Retained for backwards compatibility with older Claude Code slash-command lookups
    '.claude/commands/build-project.md': `---\ndescription: Build this project from its specification, task by task\n---\n\nRead @AGENTS.md and @plan/BUILD_PLAN.md, then @plan/PROGRESS.md. Continue with the first task that is not done. Follow every rule in AGENTS.md. After each phase, stop and summarise what works, what was tested, and what needs a human decision. $ARGUMENTS\n`,
  }
}
