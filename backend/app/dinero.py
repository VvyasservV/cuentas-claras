def pesos(centavos: int) -> str:
    """Para los mensajes que lee una persona: 8500 → "$85.00"."""
    return f"${centavos // 100:,}.{centavos % 100:02d}"
