FROM maven:3.9-eclipse-temurin-25 AS builder
WORKDIR /app
COPY pom.xml .
RUN mvn dependency:go-offline
COPY src ./src
RUN mvn package -DskipTests

FROM eclipse-temurin:25-jre-alpine
COPY --from=builder /app/target/bench-java.jar /app/bench-java.jar
EXPOSE 8080
# heap al 75% della RAM del container (il default è 25% = 128 MB: OutOfMemoryError nel Test 5)
CMD ["java", "-XX:MaxRAMPercentage=75", "-jar", "/app/bench-java.jar"]
