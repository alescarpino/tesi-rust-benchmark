package com.benchmark;

import com.fasterxml.jackson.annotation.JsonProperty;

// stesso JSON di Rust e Node (nomi snake_case) così la risposta è identica
public record Quote(
        long lines,
        @JsonProperty("discounted_lines") long discountedLines,
        @JsonProperty("total_cents") long totalCents,
        long checksum) {
}
