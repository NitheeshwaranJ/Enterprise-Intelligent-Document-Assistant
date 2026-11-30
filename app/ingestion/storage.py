
from pathlib import Path
from uuid import UUID


class LocalFileStorage:

    def __init__(
        self,
        base_path: Path | str = "data/uploads",
    ) -> None:
        self.base_path = Path(base_path)

    def save(
        self,
        content: bytes,
        extension: str,
        version_id: UUID,
    ) -> str:

        stored_filename = f"{version_id}{extension}"

        self.base_path.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination = self.base_path / stored_filename

        try:
            with destination.open("xb") as file:
                file.write(content)

        except Exception:
            destination.unlink(missing_ok=True)
            raise

        return stored_filename

    def delete(self, stored_filename: str) -> None:

        if Path(stored_filename).name != stored_filename:
            raise ValueError("Invalid stored filename.")

        destination = self.base_path / stored_filename
        destination.unlink(missing_ok=True)
