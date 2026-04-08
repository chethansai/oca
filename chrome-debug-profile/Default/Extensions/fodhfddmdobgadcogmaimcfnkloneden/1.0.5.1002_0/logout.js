const query = new URLSearchParams(window.location.search);
const htmlBase64 = query.get("html");
if (htmlBase64) {
    const html = decodeURIComponent((atob(htmlBase64))); 
    const parser = new DOMParser();
        const doc = parser.parseFromString(html, "text/html");
        const bodyTag = doc.querySelector("body");
        if (bodyTag) {
            bodyTag.removeAttribute("onload");
        }
        document.open();
        document.write(doc.documentElement.outerHTML);
        document.close();
    
        window.onload = () => {
            const form = document.querySelector("form");
            if (form) {
            form.submit();
            }
        };
    }
  