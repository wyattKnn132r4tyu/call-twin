from calltwin.twilio_api import connect_stream_twiml, signature, signature_ok, voicemail_twiml


def test_signature_matches_twilios_own_validator():
    twilio = __import__("pytest").importorskip("twilio.request_validator")
    token, url = "12345", "https://abc.trycloudflare.com/twilio/voice"
    params = {"CallSid": "CA123", "From": "+15551234567", "To": "+15557654321", "ForwardedFrom": "+15550000000"}
    expected = twilio.RequestValidator(token).compute_signature(url, params)
    assert signature(token, url, params) == expected
    assert signature_ok(token, url, params, expected)


def test_signature_rejects_tampering():
    params = {"CallSid": "CA123", "From": "+15551234567"}
    good = signature("tok", "https://x/twilio/voice", params)
    assert not signature_ok("tok", "https://x/twilio/voice", {**params, "From": "+15550000000"}, good)
    assert not signature_ok("other", "https://x/twilio/voice", params, good)
    assert not signature_ok("tok", "https://x/twilio/voice", params, None)
    assert not signature_ok("", "https://x/twilio/voice", params, good)


def test_twiml_escapes_values():
    import xml.etree.ElementTree as ET

    x = ET.fromstring(connect_stream_twiml('wss://x/s?a=1&b="2"', "abc"))
    stream = x.find("Connect/Stream")
    assert stream.get("url") == 'wss://x/s?a=1&b="2"'
    assert stream.find("Parameter").attrib == {"name": "session", "value": "abc"}
    v = voicemail_twiml(greeting_url=None, greeting_text="Hi <you>", recording_callback="https://x/vm", after_url="https://x/a")
    assert "<Say>Hi &lt;you&gt;</Say>" in v and "<Record" in v and 'action="https://x/a"' in v
