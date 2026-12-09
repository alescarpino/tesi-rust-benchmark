package com.benchmark;

import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.util.List;

@RestController
public class ItemController {

    private final JdbcTemplate jdbcTemplate;

    // qui si riceve il pool  che è stato creatto da spring
    public ItemController(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @GetMapping("/items/{id}")
    public ResponseEntity<Item> getItem(@PathVariable int id) {
        List<Item> items = jdbcTemplate.query(
                "SELECT id, name, price FROM items WHERE id = ?",
                (rs, rowNum) -> new Item(rs.getInt("id"), rs.getString("name"), rs.getBigDecimal("price")),
                id
        );
        if (items.isEmpty()) {
            return ResponseEntity.notFound().build();
        }
        return ResponseEntity.ok(items.get(0));
    }

    @PostMapping("/items")
    public ResponseEntity<Item> createItem(@RequestBody ItemPayload payload) {
        List<Item> items = jdbcTemplate.query(
                "INSERT INTO items (name, price) VALUES (?, ?) RETURNING id, name, price",
                (rs, rowNum) -> new Item(rs.getInt("id"), rs.getString("name"), rs.getBigDecimal("price")),
                payload.name(), payload.price()
        );
        return ResponseEntity.ok(items.get(0));
    }

    @PutMapping("/items/{id}")
    public ResponseEntity<Void> updateItem(@PathVariable int id, @RequestBody ItemPayload payload) {
        jdbcTemplate.update(
                "UPDATE items SET name = ?, price = ? WHERE id = ?",
                payload.name(), payload.price(), id
        );
        return ResponseEntity.ok().build();
    }

    @DeleteMapping("/items/{id}")
    public ResponseEntity<Void> deleteItem(@PathVariable int id) {
        jdbcTemplate.update("DELETE FROM items WHERE id = ?", id);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/reports/revenue-by-branch")
    public ResponseEntity<List<BranchItemRevenue>> revenueByBranch() {
        List<BranchItemRevenue> rows = jdbcTemplate.query(
                """
                SELECT
                    b.name AS branch_name,
                    i.name AS item_name,
                    SUM(cr.quantity * cr.price) AS total_revenue,
                    COUNT(*) AS line_count
                FROM contract_rows cr
                JOIN contracts c ON cr.contract_id = c.id
                JOIN branches b ON c.branch_id = b.id
                JOIN items i ON cr.item_id = i.id
                WHERE c.status IN ('approved', 'ongoing')
                  AND c.start_date BETWEEN '2025-01-01' AND '2025-12-31'
                GROUP BY b.name, i.name
                ORDER BY total_revenue DESC
                LIMIT 50
                """,
                (rs, rowNum) -> new BranchItemRevenue(
                        rs.getString("branch_name"),
                        rs.getString("item_name"),
                        rs.getBigDecimal("total_revenue"),
                        rs.getLong("line_count")
                )
        );
        return ResponseEntity.ok(rows);
    }

    // Test 3 (serializzazione): a differenza di Rust, qui non serve una struct "piatta"
    // intermedia — il RowMapper riceve il ResultSet riga per riga e può costruire
    // direttamente l'oggetto annidato (branch/item come record dentro il record principale).
    @GetMapping("/reports/contract-rows-detailed")
    public ResponseEntity<List<ContractRowDetailed>> contractRowsDetailed() {
        List<ContractRowDetailed> rows = jdbcTemplate.query(
                """
                SELECT
                    cr.contract_id,
                    b.id AS branch_id,
                    b.name AS branch_name,
                    i.id AS item_id,
                    i.name AS item_name,
                    cr.quantity,
                    cr.price,
                    ROW_NUMBER() OVER (ORDER BY cr.id) AS line_number
                FROM contract_rows cr
                JOIN contracts c ON cr.contract_id = c.id
                JOIN branches b ON c.branch_id = b.id
                JOIN items i ON cr.item_id = i.id
                ORDER BY cr.id
                LIMIT 1000
                """,
                (rs, rowNum) -> new ContractRowDetailed(
                        rs.getInt("contract_id"),
                        new BranchRef(rs.getInt("branch_id"), rs.getString("branch_name")),
                        new ItemRef(rs.getInt("item_id"), rs.getString("item_name")),
                        rs.getInt("quantity"),
                        rs.getBigDecimal("price"),
                        rs.getLong("line_number")
                )
        );
        return ResponseEntity.ok(rows);
    }

    // Test 3 (deserializzazione): @RequestBody è l'equivalente Spring dell'extractor
    // Json<T> di Axum — Jackson deserializza il body PRIMA che il metodo venga invocato,
    // "payload" arriva già come ValidateRowsPayload pronto. Nessuna scrittura su DB: il
    // costo di persistenza è già isolato nel Test 1 (CRUD).
    @PostMapping("/contract-rows/validate")
    public ResponseEntity<ValidateRowsResponse> validateContractRows(@RequestBody ValidateRowsPayload payload) {
        long received = payload.rows().size();
        long valid = payload.rows().stream()
                .filter(r -> r.itemId() > 0 && r.quantity() > 0 && r.price().compareTo(BigDecimal.ZERO) >= 0)
                .count();
        return ResponseEntity.ok(new ValidateRowsResponse(received, valid, received - valid));
    }

    // Test 4 (concorrenza): simula un'attesa di I/O senza DB né CPU. Thread.sleep è voluto:
    // è l'equivalente di una chiamata JDBC/HTTP sincrona, e con Tomcat di default (max 200
    // thread) ogni richiesta in attesa tiene occupato un thread per tutta la durata.
    @GetMapping("/concurrency/wait/{ms}")
    public ResponseEntity<Waited> simulatedIo(@PathVariable long ms) throws InterruptedException {
        Thread.sleep(ms);
        return ResponseEntity.ok(new Waited(ms));
    }

    // Test 5 (calcolo puro): il calcolo gira direttamente sul thread di Tomcat che gestisce la
    // richiesta, che è il comportamento standard di Spring per un lavoro CPU-bound (equivalente
    // allo spawn_blocking di Rust: il calcolo non blocca le altre richieste, ognuna ha il suo thread).
    private static final int MAX_QUOTE_LINES = 2_000_000; // per non sforare i 512 MB del container
    private static final int MAX_FANNKUCH_N = 12;

    // Test 5a: preventivo di noleggio su n righe
    @GetMapping("/compute/quote/{n}")
    public ResponseEntity<Quote> rentalQuote(@PathVariable int n) {
        if (n < 0 || n > MAX_QUOTE_LINES) {
            return ResponseEntity.badRequest().build();
        }
        return ResponseEntity.ok(CpuWork.computeQuote(n));
    }

    // Test 5b: fannkuch-redux su permutazioni di n elementi
    @GetMapping("/compute/fannkuch/{n}")
    public ResponseEntity<FannkuchResult> fannkuchRedux(@PathVariable int n) {
        if (n < 1 || n > MAX_FANNKUCH_N) {
            return ResponseEntity.badRequest().build();
        }
        return ResponseEntity.ok(CpuWork.fannkuch(n));
    }
}
