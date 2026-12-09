package com.benchmark;

import com.fasterxml.jackson.annotation.JsonProperty;

public record FannkuchResult(int n, long checksum, @JsonProperty("max_flips") long maxFlips) {
}
