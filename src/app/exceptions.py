class NotFoundError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ValidationError(Exception):
    """Requête refusée (400) pour une règle que le contrat OpenAPI ne peut pas exprimer."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
