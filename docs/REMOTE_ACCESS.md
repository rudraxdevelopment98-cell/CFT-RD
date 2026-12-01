# Portal ko phone se kholna (Tailscale)

Portal sirf usi computer pe khulta hai jahan bot chal raha hai (`127.0.0.1`).
Use internet pe khula chhodna **khatarnaak** hai, kyunki admin se paisa
control hota hai. Tailscale aapke PC/VPS aur phone ka ek **private network**
bana deta hai: portal sirf aapke apne devices pe khulega, aur kisi aur ko
dikhega bhi nahi. Personal use ke liye **free** hai.

## 1. Bot wale computer pe
1. https://tailscale.com/download se Tailscale install karo.
2. Google/Microsoft account se **Log in** karo.
3. Bot aur portal chalu karo (`python run.py --paperlive` aur `python -m portal`).
4. Terminal / PowerShell me ye chalao:
   ```
   tailscale serve --bg 8080
   ```
   Ye ek private HTTPS link dega, jaise
   `https://mera-pc.tail1234.ts.net`. Portal ab bhi sirf `127.0.0.1` pe sunta
   hai; Tailscale use sirf aapke devices tak, encrypted, pahunchata hai.

## 2. Phone pe
1. App Store / Play Store se **Tailscale** app install karo.
2. **Same account** se login karo aur VPN ON karo.
3. Phone ke browser me wahi link kholo → username/password daalo.

## 3. Band karna
- Portal ko phone se hatana: bot wale computer pe `tailscale serve reset`.
- Koi device khoya: https://login.tailscale.com/admin/machines se us device
  ko hata do.

## Safety yaad rakho
- Viewer login sirf dekh sakta hai. Admin login ke har action pe
  authenticator ka 6-digit code lagta hai, aur 5 galat code pe admin 10 minute
  ke liye lock ho jaata hai.
- Har admin action Telegram pe aata hai. Koi action jo aapne nahi kiya, dikhe
  to turant admin password badlo aur `python -m tools.admin_setup` dobara chalao.
- `tailscale funnel` **kabhi mat chalana**: wo portal ko poore internet pe khol
  deta hai.
