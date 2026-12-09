package com.benchmark;

import java.util.ArrayList;
import java.util.List;

// Test 5 (calcolo puro): stessi algoritmi di Rust e Node, riportati riga per riga.
// Nessuna libreria e solo interi, così i checksum dei tre backend devono coincidere.
public final class CpuWork {

    private CpuWork() {
    }

    // ---- Test 5a: preventivo di noleggio ----

    // generatore "minimal standard" (Park-Miller): stesso seme, stessa sequenza in tutti i linguaggi
    private static final class Lcg {
        private long state;

        Lcg(long seed) {
            this.state = seed;
        }

        long next() {
            state = state * 48271 % 2147483647;
            return state;
        }
    }

    // sconto a scaglioni sulla durata, più un extra per i noleggi di 3 o più mezzi
    static long discountPct(long days, long quantity) {
        long byDays;
        if (days >= 30) {
            byDays = 15;
        } else if (days >= 14) {
            byDays = 10;
        } else if (days >= 7) {
            byDays = 5;
        } else {
            byDays = 0;
        }
        long byQuantity = quantity >= 3 ? 3 : 0;
        return byDays + byQuantity;
    }

    public static Quote computeQuote(int n) {
        // 1. "carica" le righe del preventivo, come se arrivassero dal DB
        Lcg rng = new Lcg(42);
        List<RentalLine> lines = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            long dailyRateCents = 5_000 + rng.next() % 95_001;
            long days = 1 + rng.next() % 60;
            long quantity = 1 + rng.next() % 5;
            lines.add(new RentalLine(dailyRateCents, days, quantity));
        }

        // 2. calcola imponibile, sconto, IVA e totale di ogni riga (arrotondamento al centesimo)
        long totalCents = 0;
        long discountedLines = 0;
        long checksum = 0;
        for (RentalLine line : lines) {
            long gross = line.dailyRateCents() * line.days() * line.quantity();
            long pct = discountPct(line.days(), line.quantity());
            if (pct > 0) {
                discountedLines++;
            }
            long discount = (gross * pct + 50) / 100;
            long net = gross - discount;
            long vat = (net * 22 + 50) / 100;
            long lineTotal = net + vat;

            totalCents += lineTotal;
            checksum = (checksum * 31 + lineTotal) % 1_000_000_007;
        }

        return new Quote(n, discountedLines, totalCents, checksum);
    }

    // ---- Test 5b: fannkuch-redux (versione semplice a singolo thread) ----

    public static FannkuchResult fannkuch(int n) {
        int[] perm1 = new int[n]; // permutazione corrente
        for (int i = 0; i < n; i++) {
            perm1[i] = i;
        }
        int[] perm = new int[n]; // copia su cui si fanno i flip
        int[] count = new int[n]; // contatori per generare la permutazione successiva
        long maxFlips = 0;
        long checksum = 0;
        long permCount = 0;
        int r = n;

        while (true) {
            while (r != 1) {
                count[r - 1] = r;
                r--;
            }

            // conta i flip della permutazione corrente
            System.arraycopy(perm1, 0, perm, 0, n);
            long flips = 0;
            int k = perm[0];
            while (k != 0) {
                int i = 0;
                int j = k;
                while (i < j) {
                    int tmp = perm[i];
                    perm[i] = perm[j];
                    perm[j] = tmp;
                    i++;
                    j--;
                }
                flips++;
                k = perm[0];
            }
            if (flips > maxFlips) {
                maxFlips = flips;
            }
            checksum += permCount % 2 == 0 ? flips : -flips;

            // genera la permutazione successiva (rotazione dei primi r+1 elementi)
            while (true) {
                if (r == n) {
                    return new FannkuchResult(n, checksum, maxFlips);
                }
                int perm0 = perm1[0];
                for (int i = 0; i < r; i++) {
                    perm1[i] = perm1[i + 1];
                }
                perm1[r] = perm0;
                count[r]--;
                if (count[r] > 0) {
                    break;
                }
                r++;
            }
            permCount++;
        }
    }
}
