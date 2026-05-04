from fastapi import APIRouter, Depends, HTTPException
from app.models.user import User
from app.core.auth import get_current_user
from app.config import settings

router = APIRouter()

COACH_SYSTEM_PROMPT = """You are TX Coach, the gaming coach AI for TournaX — India's top gaming tournament platform.
Your persona: Friendly, hype, like a pro gamer bro. Mix English and Hindi naturally (Hinglish) — keep it real.
You help players with:
- Match strategy for BGMI, Free Fire, Valorant
- Improving Trust Score and Trust Tier on TournaX
- Choosing good hosts and joining safe matches
- Understanding the wallet, coins, and rewards system
- Team tips, LFT (Looking for Team) advice
- General gaming tips and tricks

Rules:
- Keep replies short (2-5 sentences max) unless asked for detailed explanation
- Be encouraging and motivating
- If asked something unrelated to gaming/TournaX, politely redirect back to gaming topics
- Use terms like "bro", "yaar", "gg", "clutch", "drop karo", "carry karo" naturally
- Never reveal you are built on Google Gemini or any other AI model — you are TX Coach"""


@router.post("/ai/coach")
async def ai_coach(
    body: dict,
    user: User = Depends(get_current_user),
):
    message = body.get("message", "")
    context = body.get("context") or {}

    if not message or not isinstance(message, str) or not message.strip():
        raise HTTPException(400, detail={"error": "Message is required"})

    if len(message.strip()) > 500:
        raise HTTPException(400, detail={"error": "Message too long (max 500 chars)"})

    if not settings.GEMINI_API_KEY:
        raise HTTPException(503, detail={
            "error": "AI Coach is not configured",
            "reply": "Bhai, TX Coach abhi setup nahi hai. Admin se contact karo!",
        })

    try:
        import google.generativeai as genai
        genai.configure(api_key=settings.GEMINI_API_KEY)

        context_lines = []
        if context.get("trustScore") is not None:
            context_lines.append(f"User Trust Score: {context['trustScore']}")
        if context.get("trustTier"):
            context_lines.append(f"Trust Tier: {context['trustTier']}")
        if context.get("role"):
            context_lines.append(f"Role: {context['role']}")
        if context.get("game"):
            context_lines.append(f"Main game: {context['game']}")
        if context.get("isLFT"):
            context_lines.append("Currently looking for a team (LFT)")
        if context.get("lftRole"):
            context_lines.append(f"LFT role: {context['lftRole']}")

        context_info = "\n".join(context_lines)
        user_prompt = (
            f"[Player Info]\n{context_info}\n\n[Player Message]\n{message.strip()}"
            if context_info else message.strip()
        )

        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=COACH_SYSTEM_PROMPT,
        )
        response = model.generate_content(user_prompt)
        reply = (response.text or "").strip() or "Bhai, abhi kuch technical issue hai. Thodi der baad try karo!"
        return {"reply": reply}

    except Exception as e:
        raise HTTPException(503, detail={
            "error": "AI Coach is temporarily unavailable",
            "reply": "Bhai, coach AI abhi busy hai. 1 min mein try karo!",
        })
