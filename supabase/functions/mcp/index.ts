// JEG-1012: remote MCP endpoint (Streamable HTTP) for Claude.ai connectors, ChatGPT apps and any MCP client. The
// server is server.ts, shared with mcp-public (JEG-1906); this entry serves the private profile.
//
// Deploy: supabase functions deploy mcp --no-verify-jwt
// URL:    https://<project>.supabase.co/functions/v1/mcp

import { createMcpHandler } from "./server.ts";

Deno.serve(createMcpHandler("private"));
