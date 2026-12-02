from calling_agent.transcription import prepare_model


if __name__ == "__main__":
    location = prepare_model()
    print(f"Local English speech recognition model is ready in {location}.")
