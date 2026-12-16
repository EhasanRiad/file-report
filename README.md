# ফাইল রিপোর্ট (File Report)

ডুপ্লিকেট, পুরনো আর বড় ফাইলের রিপোর্ট বানানোর ছোট Windows অ্যাপ।
**ডিফল্টে শুধু রিপোর্ট — কোনো ফাইল ডিলিট বা সরানো হয় না।**

ডেভেলপার: **ইহসান রিয়াদ / Ehasan Riad** — https://facebook.com/EhasanRiad

## চালানোর নিয়ম

1. GitHub Release থেকে `File-Report.exe` ডাউনলোড করুন।
2. ডাবল-ক্লিক করুন — ইনস্টল লাগবে না (Windows 10/11-এ সরাসরি চলে, portable single-file)।
3. প্রথমবার Windows SmartScreen সতর্কবার্তা দেখালে **More info → Run anyway** চাপুন
   (EXE-টা কোড-সাইন করা নয় বলেই এই বার্তা আসে)।

## ফিচার

- ফোল্ডার স্ক্যান — ডিফল্টে Downloads, Desktop, Documents টিক দেওয়া থাকে;
  নিজের ফোল্ডার যোগ করা/সরানো যায়
- মোট ফাইল ও সাইজ, টাইপ (extension) অনুযায়ী ভাগ
- ডুপ্লিকেট ফাইল — একই সাইজ + SHA256 হ্যাশ মিলিয়ে, অপচয়ের পরিমাণসহ
- অনেক দিন আগের ফাইল — সীমা বেছে নেওয়া যায় (ডিফল্ট ১৮০ দিন), তারিখসহ তালিকা
- সবচেয়ে বড় ৩০টি ফাইল
- HTML রিপোর্ট এক্সপোর্ট
- স্ক্যানের প্রগ্রেস দেখায়, বাতিল করা যায়, বড় ফোল্ডারেও GUI হ্যাং করে না
- ডিলিট করতে চাইলে: ডুপ্লিকেট / পুরনো / বড় ফাইল ট্যাবে টিক দিয়ে
  **Recycle Bin** বাটন — প্রতিবার কনফার্মেশন আসে, স্থায়ী ডিলিট হয় না
- লিস্টে ডাবল-ক্লিক করলে ফাইলটা Explorer-এ দেখায়

hidden/system ফাইল আর junction/symlink ফোল্ডার স্ক্যানে বাদ থাকে।

## বিল্ড (GitHub Actions)

এই রিপোতে পুশ করলেই (বা Actions ট্যাব থেকে **Run workflow**) Windows runner-এ
বিল্ড হয়ে সরাসরি GitHub Release-এ `File-Report.exe` উঠবে।
বিল্ডের সময় self-test (ডুপ্লিকেট/পুরনো/বড় ফাইল/HTML লজিক) আর GUI smoke test চলে —
কোনোটা ফেল করলে Release হবে না।

নতুন ভার্সনের জন্য দুই জায়গায় ভার্সন বদলান:

- `.github/workflows/build.yml`-এর `VERSION`
- `src/FileReport/FileReport.csproj`-এর `Version` / `FileVersion`
  (আর `Program.cs`-এর `Program.Version`)

## টেকনিক্যাল নোট

- C# WinForms, .NET Framework 4.8 — Windows 10/11-এ আগে থেকেই থাকে,
  তাই আলাদা runtime ইনস্টল ছাড়াই single-file portable EXE চলে।
- `File-Report.exe --self-test` চালালে লজিকের self-test রান হয় (CI-তে ব্যবহৃত)।
