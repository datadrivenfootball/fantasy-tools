// JEG-1906: the public AI tool (docs/public-build-spec.md section 6, docs/public-endpoint.md). The same MCP server as
// mcp (mcp/server.ts) with the public profile: it prices through get-values-public, lists only the public tools
// (mcp/public.ts), and its text and fields name no input.
//
// Env: DDF_SITE_ORIGIN (where the state codec and paste reader are read, as mcp), DDF_PUBLIC_API_URL (default
// SUPABASE_URL/functions/v1/get-values-public), DDF_PUBLIC_SITE_URL (the public site's address for result links;
// until it is set they carry the "[public site address]" placeholder).
//
// Deploy (only after Jeremy's explicit yes): supabase functions deploy mcp-public --no-verify-jwt

import { createMcpHandler } from "../mcp/server.ts";

Deno.serve(createMcpHandler("public"));
