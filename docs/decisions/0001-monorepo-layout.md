# ADR 0001: Monorepo Layout

## Status
Accepted

## Context
AI Office MCP spans Python (backend), Node.js (gateway), and TypeScript (frontend). The event schema is the contract between all three.

## Decision
Single monorepo. The event schema lives in `office-mcp-shared/` with codegen for both Python and TypeScript. This eliminates schema drift — the most common multi-repo failure mode.

## Consequences
- One CI pipeline validates all packages
- Lockfiles committed for reproducibility
- Codegen must run before builds
