"""Create the versioned local ML artifact when absent using the fixed synthetic seed."""

from app.ml.creator_model import (
    DEFAULT_METADATA_PATH,
    DEFAULT_MODEL_PATH,
    save_creator_model,
    train_creator_model,
)


def main() -> None:
    if DEFAULT_MODEL_PATH.is_file():
        print(f"Model artifact is present: {DEFAULT_MODEL_PATH.name}")
        return

    bundle = train_creator_model()
    model_path, metadata_path = save_creator_model(
        bundle,
        model_path=DEFAULT_MODEL_PATH,
        metadata_path=DEFAULT_METADATA_PATH,
    )
    print(f"Generated model artifact: {model_path.name}")
    print(f"Generated model metadata: {metadata_path.name}")


if __name__ == "__main__":
    main()
