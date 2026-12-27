# Off-script replies: before and after (27 Dec)

Same engine, same messages. Before = the build Saheb edge-tested (a5afae5). After = this commit. Run: python3 /tmp/transcripts.py <repo>.

## Before
```
## CUSTOMER_NOT_REACHABLE: tomorrow morning / not sure
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > not sure
  < (no reply)   [BOOKED reattempt]
  < Done. Your delivery is booked for Tue, 22 Dec, morning (9 AM to 1 PM). Please keep Rs 649 ready. Thank you!
## CUSTOMER_NOT_REACHABLE: tomorrow morning / ok google
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > ok google
  < (no reply)   [BOOKED reattempt]
  < Done. Your delivery is booked for Tue, 22 Dec, morning (9 AM to 1 PM). Please keep Rs 649 ready. Thank you!
## CUSTOMER_NOT_REACHABLE: tomorrow morning / asdfgh
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > asdfgh
  < Please reply yes to confirm, or tell us what to change.
## CUSTOMER_REFUSED: pata nahi
  > pata nahi
  < Samajh gaye. Bas confirm kar lein (kabhi kabhi ghar ka koi aur order kar deta hai): kya delivery cancel karke seller ko wapas bhej dein?
## CUSTOMER_NOT_REACHABLE: aaj mausam kaisa hai
  > aaj mausam kaisa hai
  < Theek hai. Mon, 21 Dec ko kis time aayein: subah, dopahar ya shaam?
## CUSTOMER_NOT_REACHABLE: hello
  > hello
  < I can only help with your boAt delivery here. Would you like us to deliver it again? Tell us a day and time.
## CUSTOMER_NOT_REACHABLE: are you a bot?
  > are you a bot?
  < I can only help with your boAt delivery here. Would you like us to deliver it again? Tell us a day and time.
## CUSTOMER_NOT_REACHABLE: where is my parcel?
  > where is my parcel?
  < I can only help with your boAt delivery here. Would you like us to deliver it again? Tell us a day and time.
## CUSTOMER_NOT_REACHABLE: the box was damaged
  > the box was damaged
  < I can only help with your boAt delivery here. Would you like us to deliver it again? Tell us a day and time.
## CUSTOMER_NOT_REACHABLE: next month
  > next month
  < I can only help with your boAt delivery here. Would you like us to deliver it again? Tell us a day and time.
## ADDRESS_ISSUE: near the temple
  > near the temple
  < Hi Asha, this is Dellivery about your boAt order (Trimmer). Our courier couldn't find your address. Please send your full address with the house or flat number, a nearby landmark and the 6-digit pincode.
## CUSTOMER_NOT_REACHABLE: tomorrow morning / what time exactly?
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > what time exactly?
  < Please reply yes to confirm, or tell us what to change.
## COD_NOT_READY: I'll pay online / busy right now
  > I'll pay online
  < To confirm: we'll switch your order to online payment of Rs 649 and send a secure payment link to your registered mobile by SMS. Is that correct?
  > busy right now
  < Please reply yes to confirm, or tell us what to change.
## CUSTOMER_NOT_REACHABLE: tomorrow morning / yes / thanks
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > yes
  < (no reply)   [BOOKED reattempt]
  < Done. Your delivery is booked for Tue, 22 Dec, morning (9 AM to 1 PM). Please keep Rs 649 ready. Thank you!
  > thanks
  < Your request is already confirmed. If you need anything else, our team is at 1800-123-4567.
```

## After
```
## CUSTOMER_NOT_REACHABLE: tomorrow morning / not sure
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > not sure
  < No problem, take your time. To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
## CUSTOMER_NOT_REACHABLE: tomorrow morning / ok google
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > ok google
  < Sorry, I didn't quite get that. To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
## CUSTOMER_NOT_REACHABLE: tomorrow morning / asdfgh
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > asdfgh
  < Sorry, I didn't quite get that. To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
## CUSTOMER_REFUSED: pata nahi
  > pata nahi
  < Koi baat nahi, aaram se bataiye. Zaroor dobara bhejenge. Kaunsa din (aaj se Thu, 24 Dec tak, Sunday nahi) aur kya time: subah, dopahar ya shaam?
## CUSTOMER_NOT_REACHABLE: aaj mausam kaisa hai
  > aaj mausam kaisa hai
  < Main yahan sirf aapki boAt delivery mein madad kar sakta hoon. Zaroor dobara bhejenge. Kaunsa din (aaj se Thu, 24 Dec tak, Sunday nahi) aur kya time: subah, dopahar ya shaam?
## CUSTOMER_NOT_REACHABLE: hello
  > hello
  < Hi Asha! Happy to send it again. Which day (today up to Thu, 24 Dec, not Sunday) and what time: morning, afternoon or evening?
## CUSTOMER_NOT_REACHABLE: are you a bot?
  > are you a bot?
  < I'm Dellivery's automated assistant. If you'd rather talk to a person, just say so. Happy to send it again. Which day (today up to Thu, 24 Dec, not Sunday) and what time: morning, afternoon or evening?
## CUSTOMER_NOT_REACHABLE: where is my parcel?
  > where is my parcel?
  < After today's attempt your parcel went back to our local delivery hub, and it goes out again on the day you choose. Happy to send it again. Which day (today up to Thu, 24 Dec, not Sunday) and what time: morning, afternoon or evening?
## CUSTOMER_NOT_REACHABLE: the box was damaged
  > the box was damaged
  < Sorry to hear that. Our team handles damaged or wrong items, so I've passed this to them. Someone will get back to you here shortly.
## CUSTOMER_NOT_REACHABLE: next month
  > next month
  < We can only re-deliver up to Thu, 24 Dec (not Sunday). Could someone at the address receive it by then? If not, tell me and I'll pass this to our team.
## ADDRESS_ISSUE: near the temple
  > near the temple
  < Please send the full address: house or flat number and street, a nearby landmark, and the 6-digit pincode.
## CUSTOMER_NOT_REACHABLE: tomorrow morning / what time exactly?
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > what time exactly?
  < The courier comes within that time window and calls your registered number before arriving. To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
## COD_NOT_READY: I'll pay online / busy right now
  > I'll pay online
  < To confirm: we'll switch your order to online payment of Rs 649 and send a secure payment link to your registered mobile by SMS. Is that correct?
  > busy right now
  < No problem, reply here whenever it suits you. To confirm: we'll switch your order to online payment of Rs 649 and send a secure payment link to your registered mobile by SMS. Is that correct?
## CUSTOMER_NOT_REACHABLE: tomorrow morning / yes / thanks
  > tomorrow morning
  < To confirm: we'll deliver on Tue, 22 Dec, morning (9 AM to 1 PM). Is that correct?
  > yes
  < (no reply)   [BOOKED reattempt]
  < Done. Your delivery is booked for Tue, 22 Dec, morning (9 AM to 1 PM). Please keep Rs 649 ready. Thank you!
  > thanks
  < You're welcome! Your request is all set. If you need anything else, our team is at 1800-123-4567.
```
