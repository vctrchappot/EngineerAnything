// Byte-accurate Sensirion SHT4x I2C model for Renode (loaded at runtime with `include @EA_SHT4x.cs`).
//
// Why: Renode 1.17's built-in I2C.SHT45 returns the first response byte on every Read(1) call. That
// works with bulk-reading controllers (STM32 I2C v2) but not with the STM32F1/F4 I2C v1 model, which
// fetches one byte per RXNE. This model keeps a response FIFO, so byte-wise and bulk reads both work.
//
// Behaviour follows the SHT4x datasheet:
//   0xFD/0xF6/0xE0 measure T+RH (high/medium/low repeatability) -> [T_msb, T_lsb, CRC, RH_msb, RH_lsb, CRC]
//   0x89 read serial number -> [SN3, SN2, CRC, SN1, SN0, CRC]
//   0x94 soft reset
//   CRC-8: polynomial 0x31, init 0xFF, no reflection, no final XOR
//   S_T  = (T  + 45) / 175 * 65535,  S_RH = (RH + 6) / 125 * 65535 (both rounded, clamped to 16 bits)
// Fault injection for firmware tests:
//   CorruptCrc   flips one bit in every returned CRC byte;
//   Disconnected ignores commands and returns 0xFF (the idle level the bus pull-ups produce). A real
//                bus would also NACK the address; Renode's I2C v1 model cannot NACK a registered
//                device, so the firmware's NACK branch is covered by code review, not by this model.
using System;
using System.Collections.Generic;
using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.I2C;

namespace Antmicro.Renode.Peripherals.Sensors
{
    public class EA_SHT4x : II2CPeripheral
    {
        public EA_SHT4x()
        {
            Reset();
        }

        public decimal Temperature { get; set; } = 25m;
        public decimal Humidity { get; set; } = 50m;
        public uint SerialNumber { get; set; } = 0x0EA00001;
        public bool CorruptCrc { get; set; }
        public bool Disconnected { get; set; }
        public ulong MeasurementCount { get; private set; }

        public void Reset()
        {
            response.Clear();
        }

        public void Write(byte[] data)
        {
            if(data.Length == 0 || Disconnected)
            {
                response.Clear();
                return;
            }
            var cmd = data[0];
            response.Clear();
            switch(cmd)
            {
                case 0xFD:
                case 0xF6:
                case 0xE0:
                    MeasurementCount++;
                    Enqueue(Raw(Temperature, -45m, 175m));
                    Enqueue(Raw(Humidity, -6m, 125m));
                    break;
                case 0x89:
                    Enqueue((ushort)(SerialNumber >> 16));
                    Enqueue((ushort)(SerialNumber & 0xFFFF));
                    break;
                case 0x94:
                    break;
                default:
                    this.Log(LogLevel.Warning, "Unsupported SHT4x command 0x{0:X2}", cmd);
                    break;
            }
        }

        public byte[] Read(int count = 1)
        {
            var result = new byte[count];
            for(var i = 0; i < count; i++)
            {
                // A real SHT4x NACKs its address when no data is ready; the I2C v1 model cannot express
                // that mid-transfer, so an empty FIFO returns 0xFF (fails the firmware CRC check).
                result[i] = (!Disconnected && response.Count > 0) ? response.Dequeue() : (byte)0xFF;
            }
            return result;
        }

        public void FinishTransmission()
        {
        }

        public static byte Crc8(byte msb, byte lsb)
        {
            byte crc = 0xFF;
            foreach(var b in new[] { msb, lsb })
            {
                crc ^= b;
                for(var bit = 0; bit < 8; bit++)
                {
                    crc = (byte)((crc & 0x80) != 0 ? (crc << 1) ^ 0x31 : crc << 1);
                }
            }
            return crc;
        }

        private static ushort Raw(decimal value, decimal offset, decimal span)
        {
            var raw = Math.Round((value - offset) / span * 65535m, MidpointRounding.AwayFromZero);
            return (ushort)Math.Max(0m, Math.Min(65535m, raw));
        }

        private void Enqueue(ushort word)
        {
            var msb = (byte)(word >> 8);
            var lsb = (byte)(word & 0xFF);
            var crc = Crc8(msb, lsb);
            if(CorruptCrc)
            {
                crc ^= 0x01;
            }
            response.Enqueue(msb);
            response.Enqueue(lsb);
            response.Enqueue(crc);
        }

        private readonly Queue<byte> response = new Queue<byte>();
    }
}
