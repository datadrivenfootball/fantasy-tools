import {proxyTo} from "../_proxy.js";

export const onRequest = proxyTo("get-values-public", ["GET", "POST", "OPTIONS"]);
