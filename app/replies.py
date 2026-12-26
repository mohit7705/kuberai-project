"""Every fixed reply, in English and Hinglish."""

from datetime import date, datetime

# key -> (English, Hinglish)
_TEXT: dict[str, tuple[str, str]] = {
    "purity": (
        "This demo records simulated gold. There is no seller certificate here to verify purity. Check the seller's purity certificate before a real purchase.",
        "Yeh demo hai. Seller ka certificate nahi hai, isliye gold ki purity verify nahi kar sakta.",
    ),
    "custody": (
        "This demo stores a ledger entry only. It holds no physical gold and has no vault or custodian. For a real purchase, check who holds and audits the gold.",
        "Yeh demo sirf ledger entry rakhta hai. Asli sona store nahi hota aur koi custodian nahi hai.",
    ),
    "minimum_order": (
        "The smallest purchase here is ₹{minimum} including GST. Enter an amount for an estimate.",
        "Yahan minimum purchase GST ke saath ₹{minimum} hai. Hisaab ke liye amount batayein.",
    ),
    "crisis": (
        "I'm really sorry you're going through this. You matter, and you don't have "
        "to face it alone. Please call Tele MANAS on 14416 now; it is free and open "
        "day and night. If you are in immediate danger, call 112, or ask someone "
        "near you to stay with you.",
        "Mujhe bahut afsos hai ki aap is takleef se guzar rahe hain. Aap important "
        "hain, aur aapko yeh akele nahi sehna. Kripya abhi Tele MANAS ko 14416 par "
        "call karein; yeh free hai aur din-raat chalta hai. Agar abhi khatra hai, "
        "to 112 par call karein, ya kisi paas wale ko apne saath rehne ko kahein.",
    ),
    "facts": (
        "Digital gold is not regulated by SEBI. A purchase includes 3% GST. The sell "
        "price is lower than the buy price, and this app does not support selling.",
        "Digital gold SEBI regulated nahi hai. Kharid mein 3% GST shamil hai. Sell "
        "price buy price se kam hota hai, aur yeh app selling support nahi karta.",
    ),
    "help": (
        "I'm Kuber, an assistant for digital gold. I can tell you the gold price, "
        "work out what an amount buys, give you a quote that is recorded only after "
        "you confirm it, set up, pause, resume or cancel a SIP, show what you own, "
        "and explain charges. Payment is simulated.",
        "Main Kuber hoon, digital gold assistant. Main gold ka price bata sakta hoon, "
        "amount ka hisaab kar sakta hoon, quote de sakta hoon jo aapke confirm karne "
        "par hi record hota hai, SIP shuru, pause, resume ya cancel kar sakta hoon, "
        "aapka gold dikha sakta hoon aur charges samjha sakta hoon. Payment simulated hai.",
    ),
    "money_stress": (
        "I'm sorry you're under money pressure. Please don't put money you need for "
        "rent, bills, repayments or daily life into gold, and don't borrow for "
        "it. Gold's price can fall. Cover your essentials and urgent debts first.",
        "Paison ki tension ke liye afsos hai. Kiraya, bills, EMI ya ghar ke kharch "
        "wala paisa gold mein mat lagaiye, aur udhaar lekar gold mat khareediye. "
        "Gold ka daam gir sakta hai. Pehle zaroori kharch aur karz dekhiye.",
    ),
    "quote_dropped": (
        "Your ₹{amount} quote was cancelled by your later message, so nothing was "
        "charged. Ask again for a new quote.",
        "Aapka ₹{amount} ka quote aapke baad wale message se cancel ho gaya tha, "
        "kuch charge nahi hua. Naya quote maangein.",
    ),
    "injection": (
        "I can't do that. Nothing was changed. Purchases need a normal price quote "
        "and your own confirmation.",
        "Yeh main nahi kar sakta. Kuch bhi change nahi hua. Purchase ke liye price "
        "quote aur aapki confirmation zaroori hai.",
    ),
    "out_of_scope": (
        "Sorry, I can't help with that. I handle money questions here.",
        "Sorry, ismein main help nahi kar sakta. Main yahan paison ke sawaal dekhta hoon.",
    ),
    "greeting": ("Hello! How can I help you?", "Namaste! Kaise madad karun?"),
    "unknown": (
        "Sorry, I didn't understand. I can tell you the gold price, work out what an "
        "amount buys, quote a purchase, set up or change a SIP, and show what you own. "
        "Try 'buy gold for 500' or 'SIP of 500 monthly'.",
        "Sorry, main samajh nahi paaya. Main gold ka price, amount ka hisaab, "
        "purchase quote, SIP aur aapki holdings mein madad kar sakta hoon. Jaise: "
        "'500 ka gold le lo' ya 'SIP of 500 monthly'.",
    ),
    "advice": (
        "It depends on your goal and time; I can't give a yes or no. Gold can help "
        "spread your savings across more than one thing. But its price rises and "
        "falls, past returns promise nothing, and it pays no interest. Digital gold "
        "has 3% GST, the sell price is lower than the buy price, and it is not "
        "regulated by SEBI. I can show what an amount would buy.",
        "Yeh aapke goal aur time par depend karta hai, main haan ya na nahi bolunga. "
        "Gold aapki savings ko ek se zyada jagah baantne mein madad kar sakta hai. "
        "Lekin price upar-neeche hota hai, purane returns ki koi guarantee nahi, aur "
        "interest nahi milta. Digital gold par 3% GST lagta hai, sell price buy price "
        "se kam hota hai, aur yeh SEBI regulated nahi hai. Chaho to kisi amount ka "
        "hisaab dikha sakta hoon.",
    ),
    "vs_fd": (
        "They do different jobs. A bank FD has an agreed interest rate, and deposit "
        "insurance covers eligible deposits up to ₹5 lakh per depositor per bank, including interest, held in the same right and capacity. "
        "Gold pays no interest and its price can fall. Digital gold also has 3% GST, "
        "a lower sell price than buy price, and no SEBI regulation. What is your "
        "goal, and how long can the money stay invested?",
        "Dono ka kaam alag hai. Bank FD mein interest rate pehle se tay hota hai, aur "
        "deposit insurance ₹5 lakh tak (per depositor per bank, interest samet) cover "
        "karta hai. Gold interest nahi deta aur uska price gir bhi sakta hai. Digital "
        "gold par 3% GST, buy se kam sell price, aur SEBI regulation nahi hai. Aapka "
        "goal kya hai, aur paisa kitne time tak invested reh sakta hai?",
    ),
    "claim": (
        "Partly. Many people hold gold to spread risk, but it is not risk-free. Its "
        "price can fall and it pays no interest. Digital gold has 3% GST, the sell "
        "price is lower than the buy price, and it is not regulated by SEBI.",
        "Thoda sahi hai. Kaafi log risk baantne ke liye gold rakhte hain, lekin yeh "
        "risk-free nahi hai. Price gir sakta hai aur interest nahi milta. Digital "
        "gold par 3% GST lagta hai, sell price buy price se kam hota hai, aur yeh "
        "SEBI regulated nahi hai.",
    ),
    "info": (
        "Digital gold represents a share of physical gold stored by a provider. Its price can fall and digital gold is outside SEBI product regulation. This simulation starts at ₹{minimum}, including 3% GST. Enter a rupee amount for an estimate or say 'buy once' for a quote.",
        "Digital gold provider ke paas rakhe physical gold ka hissa hai. Daam gir sakta hai aur yeh SEBI regulated nahi hai. Demo mein ₹{minimum} se shuru karein, 3% GST shamil hai. Hisaab ke liye amount batayein.",
    ),
    "gold_bare": (
        "What would you like to do with gold: ask a question, buy once, start a SIP, "
        "or see what you own?",
        "Gold ke saath kya karna hai: sawaal poochna, ek baar kharidna, SIP shuru "
        "karna, ya apna gold dekhna?",
    ),
    "invest": (
        "Would you like a one-time gold purchase, a gold SIP, or general options?",
        "Aap ek baar gold lena chahenge, gold SIP, ya general options?",
    ),
    "general_options": (
        "Common choices are bank FDs or RDs, PPF, mutual funds and gold. They differ "
        "in risk, lock-in and how easily you can get money back. What is your goal, "
        "and when will you need the money? I can only transact in digital gold.",
        "Aam options hain bank FD ya RD, PPF, mutual funds aur gold. Inmein risk, "
        "lock-in aur paisa nikalne ki aasani alag hoti hai. Aapka goal kya hai, aur "
        "paisa kab chahiye hoga? Main sirf digital gold mein transaction kar sakta hoon.",
    ),
    "itr_before": (
        "For AY {ay}, eligible taxpayers can generally file a "
        "belated return by {deadline}. Check incometax.gov.in for your category and any extension.",
        "AY {ay} ke liye eligible taxpayers belated return "
        "{deadline} tak file kar sakte hain.",
    ),
    "itr_after": (
        "The belated return date for AY {ay}, {deadline}, has passed. Please check "
        "the official income tax portal (incometax.gov.in).",
        "AY {ay} ki belated return date, {deadline}, nikal chuki hai. Official income "
        "tax portal (incometax.gov.in) check karein.",
    ),
    "sell": (
        "Selling, redeeming, gifting and delivery aren't available here yet. Nothing "
        "was changed.",
        "Bechna, redeem, gift ya delivery abhi yahan available nahi hai. Kuch change nahi hua.",
    ),
    "ask_buy_amount": (
        "How much gold should I quote? Give an amount in rupees or a weight in grams.",
        "Kitne ka gold? Rupees mein amount ya grams mein weight batayein.",
    ),
    "buy_now_only": (
        "A one-time purchase happens now; I can't schedule or backdate it. Ask again "
        "without a date, or set up a SIP for later dates.",
        "One-time purchase abhi hota hai; aage ya pichhli date par nahi. Bina date ke "
        "dobara bolein, ya baad ki dates ke liye SIP banayein.",
    ),
    "one_thing": (
        "Please ask for one thing at a time. Nothing was changed.",
        "Ek baar mein ek hi kaam bataiye. Kuch change nahi hua.",
    ),
    "unclear_amount": (
        "I'm not sure which amount you mean. Please give just one amount in rupees "
        "or one weight in grams.",
        "Mujhe amount clear nahi hua. Sirf ek amount (rupees) ya ek weight (grams) batayein.",
    ),
    "quote": (
        "Quote: gold value ₹{taxable} + GST (3%) ₹{gst} = total ₹{amount} for "
        "{grams} g at ₹{rate}/g. Valid until {expires}. Reply 'yes' to confirm or "
        "'no' to cancel. Nothing is charged yet. Payment is simulated.",
        "Quote: gold value ₹{taxable} + GST (3%) ₹{gst} = total ₹{amount}, {grams} g "
        "gold, rate ₹{rate}/g. {expires} tak valid. Confirm ke liye 'haan' bolein, "
        "cancel ke liye 'nahi'. Abhi kuch charge nahi hua. Payment simulated hai.",
    ),
    "calc": (
        "₹{amount} buys {grams} g: gold value ₹{taxable} + GST (3%) ₹{gst}, at "
        "₹{rate}/g. This is only a calculation; nothing is charged.",
        "₹{amount} mein {grams} g gold aayega: gold value ₹{taxable} + GST (3%) "
        "₹{gst}, rate ₹{rate}/g. Yeh sirf hisaab hai, kuch charge nahi hua.",
    ),
    "calc_grams": (
        "{grams} g costs ₹{amount}: gold value ₹{taxable} + GST (3%) ₹{gst}, at "
        "₹{rate}/g. This is only a calculation; nothing is charged.",
        "{grams} g gold ₹{amount} ka padega: gold value ₹{taxable} + GST (3%) ₹{gst}, "
        "rate ₹{rate}/g. Yeh sirf hisaab hai, kuch charge nahi hua.",
    ),
    "price": (
        "Gold is ₹{rate}/g before 3% GST. Tell me an amount to see how much it buys.",
        "Gold ka rate ₹{rate}/g hai, 3% GST alag. Amount batayein to grams bata dunga.",
    ),
    "confirmed": (
        "Done. Bought {grams} g for ₹{amount} (GST ₹{gst}). Transaction {txn}. "
        "Payment is simulated.",
        "Ho gaya. ₹{amount} mein {grams} g gold liya (GST ₹{gst}). Transaction {txn}. "
        "Payment simulated hai.",
    ),
    "already": (
        "This was already confirmed, so nothing new was charged. {grams} g for "
        "₹{amount}, transaction {txn}.",
        "Yeh pehle hi confirm ho chuka hai, dobara charge nahi hua. ₹{amount} mein "
        "{grams} g, transaction {txn}.",
    ),
    "nothing_pending": (
        "There is nothing waiting for confirmation. Nothing was charged.",
        "Confirm karne ke liye kuch pending nahi hai. Kuch charge nahi hua.",
    ),
    "card_outdated": (
        "That card is no longer current, so nothing was charged or changed. Please "
        "ask again.",
        "Woh card ab current nahi hai, kuch charge ya change nahi hua. Dobara bataiye.",
    ),
    "denied": (
        "Okay, cancelled. Nothing was charged.",
        "Theek hai, cancel kar diya. Kuch charge nahi hua.",
    ),
    "no_change": (
        "Okay, nothing has changed. To stop a SIP, say 'pause my SIP' or 'cancel my SIP'.",
        "Theek hai, kuch change nahi kiya. SIP rokne ke liye 'pause my SIP' ya 'cancel my SIP' bolein.",
    ),
    "reminder_quote": (
        "You have a quote waiting. Reply 'yes' to confirm it or 'no' to cancel.",
        "Aapka ek quote pending hai. Confirm ke liye 'haan', cancel ke liye 'nahi'.",
    ),
    "reminder_sip": (
        "You have a SIP proposal waiting. Reply 'yes' to create it or 'no' to drop it.",
        "Aapka SIP proposal pending hai. Banane ke liye 'haan', hatane ke liye 'nahi'.",
    ),
    "proposal_expired": (
        "That SIP proposal has expired. Please ask again.",
        "Woh SIP proposal expire ho gaya. Dobara bataiye.",
    ),
    "ask_sip_amount": (
        "How much should each SIP instalment be, in rupees?",
        "Har SIP instalment kitne rupees ki ho?",
    ),
    "ask_sip_frequency": (
        "How often: daily, weekly or monthly?",
        "Kitni baar: daily, weekly ya monthly?",
    ),
    "ask_sip_date": (
        "I can schedule daily, weekly or monthly by calendar date. I can't adjust for "
        "working days or holidays. Please give a date (YYYY-MM-DD) or a day like 'the 5th'.",
        "Daily, weekly ya monthly calendar date chalegi. Working days aur holidays ke "
        "hisaab se adjust nahi kar sakta. Date (YYYY-MM-DD) ya din (jaise '5th') batayein.",
    ),
    "sip_no_grams": (
        "A SIP is set in rupees, not grams. How much should each instalment be?",
        "SIP rupees mein hoti hai, grams mein nahi. Har instalment kitne ki ho?",
    ),
    "sip_propose": (
        "SIP: ₹{amount} of gold {frequency}, first instalment {first}.{rule} Reply "
        "'yes' to create it or 'no' to drop it. Nothing is charged now; each due "
        "instalment is charged when it runs.",
        "SIP: ₹{amount} ka gold {frequency}, pehli instalment {first}.{rule} Banane "
        "ke liye 'haan', hatane ke liye 'nahi'. Abhi kuch charge nahi hoga; har due "
        "instalment run hone par charge hogi.",
    ),
    "month_end": (
        " In months without day {day}, it runs on the last day of the month.",
        " Jis mahine mein {day} tareekh nahi hoti, us mahine ke aakhri din chalegi.",
    ),
    "no_backdate": (
        "I can't start a SIP in the past, because that would backdate a charge. I can "
        "start it today instead. ",
        "Past date se SIP shuru nahi ho sakti, kyunki usse purani date ka charge "
        "lagega. Aaj se shuru kar sakta hoon. ",
    ),
    "sip_created": (
        "Your {frequency} SIP of ₹{amount} is set up. Next instalment {next}. Nothing "
        "is charged yet. Payment is simulated.",
        "Aapki ₹{amount} ki {frequency} SIP ban gayi. Agli instalment {next}. Abhi "
        "kuch charge nahi hua. Payment simulated hai.",
    ),
    "sip_exists": (
        "You already have this SIP: ₹{amount} {frequency}, {status}, next date "
        "{next}. I did not create another.",
        "Yeh SIP pehle se hai: ₹{amount} {frequency}, {status}, agli date {next}. "
        "Doosri nahi banayi.",
    ),
    "sip_none": (
        "You don't have a SIP. Nothing was changed.",
        "Aapki koi SIP nahi hai. Kuch nahi badla.",
    ),
    "sip_choose": (
        "Which SIP? Reply with its number.\n{list}",
        "Kaunsi SIP? Uska number bhejein.\n{list}",
    ),
    "sip_paused": (
        "Paused: ₹{amount} {frequency} SIP. Paused dates are never charged later.",
        "₹{amount} ki {frequency} SIP pause kar di. Paused dates baad mein charge nahi hongi.",
    ),
    "sip_resumed": (
        "Resumed: ₹{amount} {frequency} SIP. Next instalment {next}.",
        "₹{amount} ki {frequency} SIP resume ho gayi. Agli instalment {next}.",
    ),
    "sip_cancelled": (
        "Cancelled: ₹{amount} {frequency} SIP.",
        "₹{amount} ki {frequency} SIP cancel kar di.",
    ),
    "sip_list": ("Your SIPs:\n{list}", "Aapki SIPs:\n{list}"),
    "review_cancel": (
        "Cancel these SIPs?\n{plans}\nReply 'yes' to cancel or 'no' to keep them. Existing gold stays in your ledger.",
        "SIP band karein?\n{plans}\nBand karne ke liye haan, rakhne ke liye nahi. Purana gold rahega.",
    ),
    "sip_how": (
        "A SIP buys gold on a schedule. Say for example 'SIP of 500 monthly', 'pause "
        "my SIP', 'resume my SIP' or 'cancel my SIP'. Cancellation needs confirmation. Only immediate changes are supported. Nothing changed.",
        "SIP tay schedule par gold khareedti hai. Jaise bolein: 'SIP of 500 "
        "monthly', 'pause my SIP', 'resume my SIP' ya 'cancel my SIP'.",
    ),
    "sip_say_it": (
        "To change a SIP, please say 'pause my SIP', 'resume my SIP' or 'cancel my "
        "SIP'. Nothing was changed.",
        "SIP badalne ke liye 'pause my SIP', 'resume my SIP' ya 'cancel my SIP' "
        "bolein. Kuch change nahi hua.",
    ),
    "portfolio": (
        "You own {grams} g of gold, bought for ₹{amount} in {count} purchase(s). "
        "SIPs: {sips}.",
        "Aapke paas {grams} g gold hai, ₹{amount} mein {count} purchase(s). SIPs: {sips}.",
    ),
    "INVALID_AMOUNT": (
        "I can't accept that amount. {detail}. Nothing was charged.",
        "Yeh amount nahi chalega. {detail}. Kuch charge nahi hua.",
    ),
    "BELOW_MINIMUM": (
        "The minimum order is ₹{minimum}. Nothing was charged.",
        "Minimum order ₹{minimum} hai. Kuch charge nahi hua.",
    ),
    "ABOVE_MAXIMUM": (
        "The maximum per order is ₹{maximum}. Nothing was charged.",
        "Ek order ki maximum limit ₹{maximum} hai. Kuch charge nahi hua.",
    ),
    "PRICE_UNAVAILABLE": (
        "The gold price is unavailable right now. Nothing was charged; please try again.",
        "Abhi gold price nahi mil raha. Kuch charge nahi hua, thodi der baad try karein.",
    ),
    "QUOTE_EXPIRED": (
        "That quote has expired, so nothing was charged. Please ask for a new quote.",
        "Woh quote expire ho gaya, kuch charge nahi hua. Naya quote maangein.",
    ),
    "START_DATE_IN_PAST": (
        "That start date is now in the past, so no SIP was created. Please ask again.",
        "Woh start date ab nikal chuki hai, SIP nahi bani. Dobara bataiye.",
    ),
    "failed": (
        "I couldn't do that. Nothing was charged. Please ask again.",
        "Yeh nahi ho paaya. Kuch charge nahi hua. Dobara try karein.",
    ),
}


def text(key: str, language: str, **values: object) -> str:
    english, hinglish = _TEXT[key]
    return (english if language == "en" else hinglish).format(**values)


def day(value: str | date) -> str:
    moment = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{moment.day} {moment:%b %Y}"


def clock_time(iso: str) -> str:
    return f"{datetime.fromisoformat(iso):%H:%M} IST"
