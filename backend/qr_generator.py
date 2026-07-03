import qrcode

batch_id = "BATCH101"

url = f"https://trustflow-ziis.netlify.app"

img = qrcode.make(url)

img.save(f"{batch_id}_FINAL_QR.png")

print("Final QR Generated Successfully!")
print(url)