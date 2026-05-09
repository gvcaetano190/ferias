import os
import django
import json
import logging
from django.test import RequestFactory

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'project.settings')
django.setup()

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger()
logger.setLevel(logging.DEBUG)

from apps.bot.views import webhook

payload = {
  "event": "messages.upsert",
  "data": {
    "message": {
      "key": {
        "remoteJid": "120363387414003541@g.us",
        "participant": "5511999999999@s.whatsapp.net",
        "fromMe": False,
        "id": "12345"
      },
      "message": {
        "conversation": "quem sai de ferias hj"
      }
    }
  }
}

factory = RequestFactory()
request = factory.post('/bot/webhook/', json.dumps(payload), content_type='application/json')
response = webhook(request)
print("Response Status:", response.status_code)
print("Response Content:", response.content)
