using System.Drawing;
class Test
{
    static void Main()
    {
        foreach (int scale in new[] { 1, 2, 3 })
        {
            var window = new Rectangle(-1000, 10, 900, 700);
            var caption = new Rectangle(900 - 138 * scale, 0, 138 * scale, 30 * scale);
            if (Tray.CloseButton(window, caption) != new Rectangle(-100 - 46 * scale, 10, 46 * scale, 30 * scale))
                throw new System.Exception("Incorrect close button");
            caption.X += 50;
            if (!Tray.CloseButton(window, caption).IsEmpty)
                throw new System.Exception("Unsafe bounds");
        }
        System.Console.WriteLine("DPI and invalid bounds OK");
        foreach (string initial in new[] { "connected", "disconnected", "disconnecting", "stuck" })
        {
            int posts = 0, waits = 0;
            bool ok = Tray.Disconnect(
                a =>
                {
                    if (a == "disconnect")
                    {
                        posts++;
                        return "";
                    }
                    return initial == "stuck" ? "disconnecting" : waits >= 2 ? "disconnected" : initial;
                },
                () => waits++);
            if (ok == (initial == "stuck") || posts != (initial == "connected" ? 1 : 0))
                throw new System.Exception();
            System.Console.WriteLine(initial + " OK");
        }
    }
}
