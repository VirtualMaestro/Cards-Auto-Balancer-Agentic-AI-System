"""Main entry point for Card Battle Auto-Balancer UI.

Run this file to launch the Gradio web interface:
    python app.py

The UI will be available at http://localhost:7860
"""

from src.ui.app import main

if __name__ == "__main__":
    # Windows console may not support emojis - use fallback
    try:
        print("🎮 Launching Card Battle Auto-Balancer UI...")
        print("📍 Open your browser to: http://localhost:7860")
        print("🛑 Press Ctrl+C to stop the server")
    except (UnicodeEncodeError, UnicodeDecodeError):
        print("Launching Card Battle Auto-Balancer UI...")
        print("Open your browser to: http://localhost:7860")
        print("Press Ctrl+C to stop the server")

    print("-" * 50)
    main()
