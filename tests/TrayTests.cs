class Test
{
    static void Main()
    {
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
