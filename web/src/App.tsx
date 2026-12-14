import { Link, Route, Routes } from 'react-router-dom'
import InvoicesPage from './pages/InvoicesPage'
import ReviewPage from './pages/ReviewPage'

export default function App() {
  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">
          Invoice Extractor
        </Link>
        <span className="tagline">Faturas em dados estruturados, com revisão humana</span>
      </header>
      <main className="container">
        <Routes>
          <Route path="/" element={<InvoicesPage />} />
          <Route path="/invoices/:id" element={<ReviewPage />} />
          <Route path="*" element={<p>Página não encontrada. <Link to="/">Voltar</Link></p>} />
        </Routes>
      </main>
    </>
  )
}
