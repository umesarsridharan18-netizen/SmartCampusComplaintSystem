
import os
from google import genai
from dotenv import load_dotenv

# Load environment variables from the project root .env file
load_dotenv(override=True)

API_KEY = os.getenv("GEMINI_API_KEY")

# Initialize Gemini client
client = genai.Client(api_key=API_KEY) if API_KEY else None


def generate_ai_response(prompt):
    """
    Generate an AI response using the Gemini API.
    """

    if client is None:
        return "AI assistant is not configured yet. Please configure the Gemini API key."

    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )

        return response.text or "The AI could not generate a response."

    except Exception as error:
        print("Gemini error:", str(error))
        return "Sorry, the AI assistant is temporarily unavailable. Please try again later."
