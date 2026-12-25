"""show.py <folder> ...: print the pictures and small text files as Base64, because this session cannot load artifacts."""
import base64, os, sys
for folder in sys.argv[1:]:
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        path=os.path.join(folder,name)
        if name.endswith((".png",".jpg",".json",".txt")) and os.path.getsize(path)<3_000_000:
            text=base64.b64encode(open(path,"rb").read()).decode()
            print("BEGIN-PNG "+name); print("\n".join(text[i:i+3000] for i in range(0,len(text),3000))); print("END-PNG",flush=True)
