package com.benchmark;

import com.fasterxml.jackson.annotation.JsonProperty;

// stesso JSON di Rust e Node ({"waited_ms": ...}) così il payload di risposta è identico
public record Waited(@JsonProperty("waited_ms") long waitedMs) {
}
