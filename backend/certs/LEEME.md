# Certificado público de Local IA (servidor del profesor)

`localia-root-ca.crt` es la autoridad certificadora **pública** "Local IA LAN Root CA" que el kit del alumno (LocalIA_Alumnos.zip, 18-nov-2026)
incluye para verificar el HTTPS de `https://192.168.4.59:8443`. No es un secreto: la clave privada de la CA no está aquí. La huella SHA-256 está en
`HUELLA-SHA256.txt`. El backend la usa como `verify=` en httpx (`LOCALIA_CERT` en `.env`); nunca se desactiva la validación TLS.
La API key individual del alumno sí es secreta y va solo en `backend/.env` (`LOCALIA_CLAVE`), nunca en el repo.
