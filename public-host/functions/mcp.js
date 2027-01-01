import {proxyTo} from "./_proxy.js";

export const onRequest = proxyTo("mcp-public", ["GET", "POST", "OPTIONS"]);
