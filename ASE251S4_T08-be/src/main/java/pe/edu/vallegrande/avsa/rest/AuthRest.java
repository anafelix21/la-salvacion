package pe.edu.vallegrande.avsa.rest;

import org.springframework.web.bind.annotation.*;
import reactor.core.publisher.Mono;

import java.util.Map;
import java.util.UUID;

/**
 * Auth endpoint para el login del frontend AVSA.
 * Autenticación simple por usuario/contraseña hardcodeada.
 * En producción se reemplazaría por Spring Security + JWT.
 */
@RestController
@RequestMapping("/api/auth")
@CrossOrigin(originPatterns = "*")
public class AuthRest {

    private static final Map<String, String> USERS = Map.of(
        "admin",     "admin123",
        "alexandra", "avsa2026",
        "avsa",      "avsa2026"
    );

    @PostMapping("/login")
    public Mono<Map<String, Object>> login(@RequestBody Map<String, String> body) {
        System.out.println("🔵 LOGIN REQUEST RECEIVED");
        System.out.println("🔵 Body: " + body);
        String username = body.getOrDefault("username", "").trim();
        String password = body.getOrDefault("password", "").trim();
        System.out.println("🔵 Username: '" + username + "' Password: '" + password + "'");

        String stored = USERS.get(username.toLowerCase());
        if (stored == null || !stored.equals(password)) {
            return Mono.error(new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.UNAUTHORIZED,
                "Credenciales incorrectas"
            ));
        }

        String token = UUID.randomUUID().toString().replace("-", "");
        return Mono.just(Map.of(
            "token", token,
            "user",  Map.of(
                "id",    username.toLowerCase(),
                "name",  username,
                "role",  "ADMIN",
                "email", username + "@avsa.local"
            )
        ));
    }
}
